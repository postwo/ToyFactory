"""예외 처리 테스트."""
import threading
import time

import numpy as np
import pytest
from hand_gesture.camera import Camera, Frame, ThreadedCamera
from hand_gesture.classifier import NO_HAND, GestureClassifier
from hand_gesture.config import CameraConfig, ConfirmConfig, RuntimeConfig, SmoothingConfig
from hand_gesture.dataset import COLUMNS, LandmarkDataset
from hand_gesture.detector import Hand
from hand_gesture.errors import CameraError, ConfigError, DatasetError, ModelLoadError
from hand_gesture.features import HandShapeFeatures
from hand_gesture.filters import HandSmoother
from hand_gesture.labels import Action, Gesture
from hand_gesture.pipeline import GestureRecognizer, RecognitionError
from synthetic import make_hand
from test_training_pipeline import FakeDetector, train


# ---- 설정값 ----
@pytest.mark.parametrize("kwargs", [dict(window=5, min_votes=7), dict(min_prob=1.5), dict(window=0)])
def test_invalid_confirm_config(kwargs):
    with pytest.raises(ConfigError):
        ConfirmConfig(**kwargs)


def test_invalid_camera_config():
    with pytest.raises(ConfigError):
        CameraConfig(fourcc="MJ")


# ---- 데이터셋 ----
def test_load_skips_broken_rows(synthetic_csv, caplog):
    with open(synthetic_csv, "a") as f:
        f.write("999,OPEN,Right,0.9,0.1,0.2\n")                       # 강제 종료로 잘린 줄
        f.write(",".join(["998", "TYPO", "Right"] + ["0.1"] * (len(COLUMNS) - 3)) + "\n")  # 모르는 라벨
        f.write(",".join(["997", "OPEN", "Right"] + ["nan"] * (len(COLUMNS) - 3)) + "\n")  # NaN
    s = LandmarkDataset(synthetic_csv).load()
    assert len(s) == len(Gesture.trainable()) * 4 * 40
    assert "3개를 건너뜁니다" in caplog.text


def test_writer_fixes_truncated_last_line(synthetic_csv, rng):
    with open(synthetic_csv, "a") as f:
        f.write("999,OPEN,Ri")                                         # 줄바꿈 없이 잘림
    with LandmarkDataset(synthetic_csv).writer() as w:
        w.write(100, "OPEN", make_hand(Gesture.OPEN, rng))
    s = LandmarkDataset(synthetic_csv).load()
    assert (s.sessions == 100).sum() == 1                              # 새 줄이 잘린 줄에 붙지 않음


def test_writer_refuses_old_format(tmp_path):
    path = tmp_path / "old.csv"
    path.write_text("session,label,handedness,x0\n0,OPEN,Right,0.1\n")
    with pytest.raises(DatasetError):
        LandmarkDataset(str(path)).writer()
    with pytest.raises(DatasetError):
        LandmarkDataset(str(path)).load()


def test_header_only_dataset(tmp_path, rng):
    path = str(tmp_path / "empty.csv")
    LandmarkDataset(path).writer().close()            # 헤더만 쓰고 종료
    ds = LandmarkDataset(path)
    assert len(ds.load()) == 0 and ds.load().stats() == {} and ds.next_session() == 0
    with pytest.raises(DatasetError):
        from hand_gesture.evaluation import SessionCrossValidator
        from hand_gesture.features import HandShapeFeatures
        SessionCrossValidator(HandShapeFeatures()).evaluate(ds.load(), GestureClassifier)
    with ds.writer() as w:                             # 이어서 수집 가능
        w.write(0, "OPEN", make_hand(Gesture.OPEN, rng))
    assert len(ds.load()) == 1


def test_missing_dataset(tmp_path):
    with pytest.raises(DatasetError):
        LandmarkDataset(str(tmp_path / "none.csv")).load()


def test_fit_needs_two_labels():
    with pytest.raises(ValueError):
        GestureClassifier().fit(np.zeros((4, HandShapeFeatures().dim)), np.array(["OPEN"] * 4))


# ---- 모델 파일 ----
def test_load_missing_and_corrupt_model(tmp_path):
    with pytest.raises(ModelLoadError):
        GestureClassifier.load(str(tmp_path / "none.joblib"))
    bad = tmp_path / "bad.joblib"
    bad.write_bytes(b"not a model")
    with pytest.raises(ModelLoadError):
        GestureClassifier.load(str(bad))


def test_nan_landmarks_give_no_hand(synthetic_csv):
    clf = train(LandmarkDataset(synthetic_csv).load())
    nan = np.full((21, 3), np.nan, np.float32)
    assert clf.predict(Hand(nan, nan, "Right")) == NO_HAND


# ---- 파이프라인 ----
class FlakyDetector(FakeDetector):
    """지정한 프레임에서 예외를 냄."""

    def __init__(self, hands, fail_at):
        super().__init__(hands)
        self.fail_at, self.i = set(fail_at), -1

    def detect(self, image, timestamp):
        self.i += 1
        h = super().detect(image, timestamp)
        if self.i in self.fail_at:
            raise RuntimeError("mediapipe error")
        return h


def test_pipeline_survives_single_errors(synthetic_csv, rng):
    clf = train(LandmarkDataset(synthetic_csv).load())
    hands = [make_hand(Gesture.CLOSED, rng) for _ in range(20)]
    rec = GestureRecognizer(FlakyDetector(hands, fail_at={2, 5}), clf)
    results = [rec.process(None, i / 30.0) for i in range(20)]
    assert results[2].error is not None and results[2].hand is None
    assert [r.command.action for r in results if r.command] == [Action.STOP]


def test_pipeline_raises_after_many_errors(synthetic_csv, rng):
    clf = train(LandmarkDataset(synthetic_csv).load())
    hands = [make_hand(Gesture.OPEN, rng) for _ in range(10)]
    rec = GestureRecognizer(FlakyDetector(hands, fail_at=range(10)), clf, runtime=RuntimeConfig(max_consecutive_errors=5))
    with pytest.raises(RecognitionError):
        for i in range(10):
            rec.process(None, i / 30.0)


def test_smoother_resets_after_gap(rng):
    s = HandSmoother(SmoothingConfig(max_gap=0.3))
    a, b = make_hand(Gesture.OPEN, rng), make_hand(Gesture.CLOSED, rng)
    s(a, 0.0)
    out = s(b, 1.0)                                    # 1초 비었으면 이전 손과 섞지 않음
    np.testing.assert_allclose(out.world, b.world, atol=1e-6)


# ---- 카메라 (실제 장치 없이 열기/읽기를 흉내 냄) ----
class FakeCamera(Camera):
    def __init__(self, opens, frames, **kw):
        super().__init__(CameraConfig(reconnect_interval=0.01, **kw))
        self.opens, self.frames = list(opens), list(frames)
        self._cap = None

    def _open_device(self):
        ok = self.opens.pop(0) if self.opens else False
        self._cap = object() if ok else None
        return ok

    def _release_device(self):
        self._cap = None

    def _grab(self):
        if self._cap is None or not self.frames:
            return None
        ok = self.frames.pop(0)
        return Frame(np.zeros((4, 4, 3), np.uint8), time.monotonic()) if ok else None

    @property
    def actual_settings(self):
        return 640, 480, 30.0


def test_camera_open_retries_then_fails():
    cam = FakeCamera(opens=[False, False, False], frames=[])
    with pytest.raises(CameraError):
        cam.open()


def test_camera_open_succeeds_on_retry():
    cam = FakeCamera(opens=[False, True], frames=[True]).open()
    assert cam.read() is not None


def test_camera_reconnects_after_disconnect():
    cam = FakeCamera(opens=[True, False, True], frames=[True, False, True]).open()
    assert cam.read() is not None
    assert cam.read() is not None                      # 끊김 → 1번 실패 → 재연결 성공
    assert cam.reconnects == 1


def test_camera_gives_up_after_max_reconnects():
    cam = FakeCamera(opens=[True], frames=[True, False], max_reconnects=2).open()
    assert len(list(cam)) == 1


class StuckThreadedCamera(ThreadedCamera):
    """첫 연결 뒤 프레임이 영영 안 오고 재연결도 계속 실패하는 카메라."""

    def __init__(self):
        super().__init__(CameraConfig(reconnect_interval=0.01))
        self._first = True

    def _open_device(self):
        ok, self._first = self._first, False
        return ok

    def _release_device(self):
        pass

    def _grab(self):
        return None

    @property
    def actual_settings(self):
        return 640, 480, 30.0


def test_threaded_camera_close_unblocks_reader():
    cam = StuckThreadedCamera().open()
    out = []
    t = threading.Thread(target=lambda: out.append(cam.read()))
    t.start()
    time.sleep(0.05)
    cam.close()
    t.join(timeout=2)
    assert not t.is_alive() and out == [None]
