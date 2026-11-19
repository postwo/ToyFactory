"""녹화 → 추출 왕복 시험. 카메라·창·MediaPipe 없이 합성 프레임과 가짜 검출기로 돈다."""
import csv
import os

import numpy as np
import pytest

from hand_gesture import GestureConfig
from hand_gesture.camera import Frame
from hand_gesture.cli import override
from hand_gesture.dataset import COLUMNS
from hand_gesture.detector import Hand
from kit_transfer.collect import sessions_path
from kit_transfer.recording import Manifest, RecordApp, extract_pending, next_session

FPS = 30


class FakeCamera:
    reconnects = 0


class FakeDetector:
    """밝은 프레임에만 손이 있다고 본다 (영상 압축을 거쳐도 남는 신호)."""

    instances = 0

    def __init__(self):
        FakeDetector.instances += 1
        self._last = -1.0

    def detect(self, image, t):
        assert t > self._last, "VIDEO 모드처럼 시각이 늘어나야 함"
        self._last = t
        if image.mean() < 128:
            return []
        lm = np.random.default_rng(0).uniform(0.3, 0.6, (21, 3)).astype(np.float32)
        return [Hand(lm, lm * 0.1, "Left")]

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass


def _frames(n, t0, bright_every=1):
    for i in range(n):
        value = 200 if i % bright_every == 0 else 20
        yield Frame(np.full((48, 64, 3), value, np.uint8), t0 + i / FPS)


def _record(app, key, t0, seconds, bright_every=1):
    frames = list(_frames(int((app.delay + seconds) * FPS) + 3, t0, bright_every))
    app.on_key(key, frames[0])
    for f in frames:
        app.step(f)
    return frames[-1].timestamp


@pytest.fixture
def setup(tmp_path):
    config = GestureConfig.from_env()
    config.collect = override(config.collect, delay=0.1)
    csv_path = str(tmp_path / "kit_hands.csv")
    video_dir = str(tmp_path / "videos")
    return config, csv_path, video_dir


def test_record_then_extract(setup):
    config, csv_path, video_dir = setup
    app = RecordApp(config, "p1", "bright", duration=1.0, dataset_csv=csv_path, video_dir=video_dir)
    t = _record(app, "b", 0.0, 1.0)
    _record(app, "e", t + 1, 1.0, bright_every=2)   # 절반만 손이 보임
    app.on_stop(FakeCamera())

    rows = Manifest(video_dir).rows()
    assert [(r["session"], r["label"]) for r in rows] == [("0", "HOLDING_BOX"), ("1", "EMPTY_HAND")]
    for r in rows:
        assert os.path.exists(os.path.join(video_dir, r["file"]))
        assert int(r["frames"]) >= FPS   # 1초 이상

    FakeDetector.instances = 0
    results = extract_pending(FakeDetector, csv_path, video_dir)
    assert FakeDetector.instances == 2   # 영상마다 새 검출기
    (s0, l0, saved0, total0, hand0), (s1, l1, saved1, total1, _) = results
    assert (l0, saved0, hand0) == ("HOLDING_BOX", total0, "Left")
    assert l1 == "EMPTY_HAND" and 0 < saved1 < total1

    with open(csv_path, newline="") as f:
        reader = csv.reader(f)
        assert next(reader) == COLUMNS
        assert sum(1 for _ in reader) == saved0 + saved1
    with open(sessions_path(csv_path), newline="") as f:
        log_rows = list(csv.DictReader(f))
    assert [(r["session"], r["person"], r["light"]) for r in log_rows] == [("0", "p1", "bright"), ("1", "p1", "bright")]

    # 두 번째 실행은 이미 뽑은 회차를 건너뜀
    assert extract_pending(FakeDetector, csv_path, video_dir) == []


def test_max_frames(setup):
    config, csv_path, video_dir = setup
    app = RecordApp(config, "p1", "dark", duration=1.0, dataset_csv=csv_path, video_dir=video_dir)
    _record(app, "b", 0.0, 1.0)
    [(_, _, saved, total, _)] = extract_pending(FakeDetector, csv_path, video_dir, max_frames=10)
    assert saved == 10 < total


def test_cancel_and_short_stop_leave_nothing(setup):
    config, csv_path, video_dir = setup
    app = RecordApp(config, "p1", "bright", duration=3.0, dataset_csv=csv_path, video_dir=video_dir)
    frames = list(_frames(30, 0.0))
    app.on_key("b", frames[0])
    for f in frames[:15]:
        app.step(f)
    app.on_key("x", frames[15])                      # 녹화 중 취소
    app.on_key("e", frames[16])
    for f in frames[16:]:
        app.step(f)
    app.on_stop(FakeCamera())                        # 1초 미만에서 종료 → 버림
    assert Manifest(video_dir).rows() == []
    assert not os.path.exists(video_dir) or os.listdir(video_dir) == []


def test_session_numbers_continue_after_existing_data(setup):
    config, csv_path, video_dir = setup
    with open(csv_path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(COLUMNS)
        w.writerow([7, "HOLDING_BOX", "Left", 1.0] + [0.5] * 126)
    assert next_session(csv_path, Manifest(video_dir)) == 8
    app = RecordApp(config, "p1", "bright", duration=1.0, dataset_csv=csv_path, video_dir=video_dir)
    _record(app, "b", 0.0, 1.0)
    assert Manifest(video_dir).rows()[0]["session"] == "8"
    assert next_session(csv_path, Manifest(video_dir)) == 9
