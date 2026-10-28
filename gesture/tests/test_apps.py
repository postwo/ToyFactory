"""실행 프로그램 본체 시험: 카메라와 창을 가짜로 바꿔서 웹캠 없이 돌림."""
import dataclasses
from contextlib import contextmanager

import numpy as np
import pytest
from hand_gesture import GestureConfig
from hand_gesture.apps import base
from hand_gesture.apps.base import CameraApp
from hand_gesture.apps.train import Trainer
from hand_gesture.camera import Frame
from hand_gesture.cli import override
from hand_gesture.config import CollectConfig, TrainConfig
from hand_gesture.dataset import LandmarkDataset
from hand_gesture.labels import Action, Command, Direction, Gesture
from hand_gesture.pipeline import GestureRecognizer
from synthetic import make_hand
from test_training_pipeline import FakeDetector, train


class FakeCamera:
    actual_settings = (640, 480, 30.0)
    reconnects = 0

    def __init__(self, n):
        self.frames = [Frame(np.zeros((480, 640, 3), np.uint8), i / 30.0) for i in range(n)]

    def __iter__(self):
        return iter(self.frames)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass


class FakeWindow:
    """keys: {프레임 번호: 키}. 마지막에 q를 누르려면 {n: "q"}."""

    def __init__(self, keys):
        self.keys, self.shown = keys, 0

    def show(self, image):
        key = self.keys.get(self.shown, "")
        self.shown += 1
        return key

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass


class RecordingApp(CameraApp):
    def __init__(self, config):
        super().__init__(config)
        self.events = []

    def open_resources(self, stack):
        self.events.append("open")

    def step(self, frame):
        self.events.append(("step", round(frame.timestamp * 30)))

    def on_key(self, key, frame):
        if key:
            self.events.append(("key", key))

    def on_stop(self, camera):
        self.events.append("stop")


def run_app(monkeypatch, app_cls, keys, n=10):
    config = GestureConfig()
    monkeypatch.setattr(base, "create_camera", lambda cfg: FakeCamera(n))
    monkeypatch.setattr(base, "Window", lambda title: FakeWindow(keys))
    app = app_cls(config)
    app.run()
    return app


def test_camera_app_calls_hooks_in_order_and_stops_on_q(monkeypatch):
    app = run_app(monkeypatch, RecordingApp, {1: "x", 3: "q"})
    assert app.events == ["open", ("step", 0), ("step", 1), ("key", "x"), ("step", 2), ("step", 3), "stop"]


def test_camera_app_runs_on_stop_even_if_step_fails(monkeypatch):
    class Broken(RecordingApp):
        def step(self, frame):
            raise RuntimeError("boom")

    monkeypatch.setattr(base, "create_camera", lambda cfg: FakeCamera(3))
    monkeypatch.setattr(base, "Window", lambda title: FakeWindow({}))
    app = Broken(GestureConfig())
    with pytest.raises(RuntimeError):
        app.run()
    assert app.events == ["open", "stop"]


def test_camera_app_ends_when_camera_runs_out(monkeypatch, caplog):
    app = run_app(monkeypatch, RecordingApp, {}, n=3)
    assert app.events[-1] == "stop" and len([e for e in app.events if e != "open" and e != "stop"]) == 3
    assert "더 받을 수 없어" in caplog.text


def test_override_skips_none():
    c = CollectConfig()
    assert override(c, count=None, delay=None) == c
    assert override(c, count=7) == dataclasses.replace(c, count=7)
    with pytest.raises(Exception):
        override(c, count=0)        # 값 검사는 그대로 거침


def test_trainer_writes_loadable_model(synthetic_csv, tmp_path, capsys):
    config = dataclasses.replace(GestureConfig(), train=TrainConfig(cv_splits=4, augment_copies=1, n_estimators=20))
    out = str(tmp_path / "m.joblib")
    Trainer(config).run(synthetic_csv, out)
    assert "교차 검증" in capsys.readouterr().out
    from hand_gesture.classifier import GestureClassifier
    assert GestureClassifier.load(out).is_fitted


def test_pointing_side_matches_finger_direction(rng):
    sides = {make_hand(Gesture.POINT_SIDE, rng, rotate=False, noise=0).pointing_side() for _ in range(20)}
    assert sides == {Direction.LEFT, Direction.RIGHT}
    up = {make_hand(Gesture.OPEN, rng, rotate=False, noise=0).pointing_side() for _ in range(5)}
    assert up == {Direction.NONE}                      # 손가락이 위를 향하면 방향 없음


def test_command_direction_only_for_turn():
    assert Command.from_gesture(Gesture.POINT_SIDE, Direction.LEFT) == Command(Action.TURN, Direction.LEFT)
    assert Command.from_gesture(Gesture.OPEN, Direction.LEFT) == Command(Action.START, Direction.NONE)
    assert str(Command(Action.TURN, Direction.RIGHT)) == "TURN RIGHT"


def test_recognizer_reports_direction_every_frame(synthetic_csv, rng):
    clf = train(LandmarkDataset(synthetic_csv).load())
    left = [make_hand(Gesture.POINT_SIDE, rng, rotate=False) for _ in range(30)]
    left = [h for h in left if h.pointing_side() is Direction.LEFT][:12]
    right = [h for h in (make_hand(Gesture.POINT_SIDE, rng, rotate=False) for _ in range(30))
             if h.pointing_side() is Direction.RIGHT][:12]
    rec = GestureRecognizer(FakeDetector(left + right), clf, smoother=lambda hand, t: hand)
    results = [rec.process(None, i / 30.0) for i in range(len(left + right))]
    turns = [r.command for r in results if r.command is not None]
    assert len(turns) == 1 and turns[0].action is Action.TURN        # 라벨이 같으면 명령은 한 번
    assert results[11].direction is Direction.LEFT and results[-1].direction is Direction.RIGHT
