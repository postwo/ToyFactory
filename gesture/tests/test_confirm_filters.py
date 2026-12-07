import numpy as np
from hand_gesture.config import ConfirmConfig
from hand_gesture.confirm import HoldGate, MajorityVoteConfirmer
from hand_gesture.filters import OneEuroFilter
from hand_gesture.labels import Action, Command, Gesture

O, C, N = Gesture.OPEN, Gesture.CLOSED, Gesture.NONE


def feed(confirmer, seq):
    return [(i, e) for i, g in enumerate(seq) if (e := confirmer.update(g, 0.9)) is not None]


def test_confirms_once_after_min_votes():
    assert feed(MajorityVoteConfirmer(), [O] * 15) == [(6, O)]


def test_single_glitch_does_not_change_confirmed():
    c = MajorityVoteConfirmer()
    feed(c, [O] * 10)
    assert feed(c, [C, C, O, O, O]) == []
    assert c.confirmed is O


def test_hand_down_returns_to_none():
    c = MajorityVoteConfirmer()
    assert feed(c, [O] * 10 + [N] * 10) == [(6, O), (16, N)]


def test_custom_window():
    c = MajorityVoteConfirmer(ConfirmConfig(window=4, min_votes=3))
    assert feed(c, [C] * 4) == [(2, C)]


def test_confidence_is_mean_of_votes():
    c = MajorityVoteConfirmer()
    for p in [0.8] * 3 + [1.0] * 4:
        c.update(O, p)
    assert abs(c.confidence - (0.8 * 3 + 4.0) / 7) < 1e-9


def test_command_mapping():
    expected = {Gesture.OPEN: Action.START, Gesture.CLOSED: Action.STOP, Gesture.OK_SIGN: Action.MODE_SWITCH,
                Gesture.THUMB_UP: Action.FORWARD, Gesture.POINT_SIDE: Action.TURN, Gesture.SHAKA: Action.SPIN,
                Gesture.OTHER: Action.NONE, Gesture.NONE: Action.NONE}
    assert {g: Command.from_gesture(g).action for g in Gesture} == expected


def test_every_label_has_unique_collect_key():
    keys = [g.spec.key for g in Gesture.trainable()]
    assert all(keys) and len(set(keys)) == len(keys) and "q" not in keys
    assert {g.spec.key: g for g in Gesture.trainable()} == {k: Gesture.from_key(k) for k in keys}
    assert Gesture.from_key("z") is None


def test_hold_gate_immediate_label_fires_once():
    gate = HoldGate()
    assert [gate.update(O, t) for t in (0.0, 0.1, 0.2)] == [O, None, None]


def test_hold_gate_waits_configured_seconds():
    hold = ConfirmConfig().hold_seconds[Gesture.OK_SIGN.value]
    gate = HoldGate(ConfirmConfig().hold_seconds)
    ok = Gesture.OK_SIGN
    assert gate.update(ok, 0.0) is None and gate.update(ok, hold - 0.1) is None
    assert gate.update(ok, hold) is ok and gate.update(ok, hold + 0.5) is None


def test_hold_gate_uses_custom_seconds():
    gate = HoldGate({Gesture.OPEN.value: 0.5})
    assert gate.update(O, 0.0) is None and gate.update(O, 0.5) is O


def test_hold_gate_restarts_when_gesture_changes():
    gate = HoldGate()
    ok = Gesture.OK_SIGN
    gate.update(ok, 0.0)
    assert gate.update(O, 1.5) is O          # 중간에 바뀌면 OK 사인은 취소
    assert gate.update(ok, 1.6) is None
    assert gate.update(ok, 3.5) is None      # 1.6에서 다시 셈
    assert gate.update(ok, 3.6) is ok


def test_one_euro_reduces_noise_and_follows_steps(rng):
    f = OneEuroFilter(min_cutoff=1.5, beta=5.0)
    t = np.arange(300) / 30.0
    noisy = 0.5 + rng.normal(0, 0.01, 300)
    out = np.array([f(np.array([x]), ti)[0] for x, ti in zip(noisy, t)])
    assert out[30:].std() < noisy[30:].std() * 0.6
    f.reset()
    step = [f(np.array([0.0 if i < 10 else 1.0]), i / 30.0)[0] for i in range(25)]
    assert step[-1] > 0.9  # 큰 움직임에는 0.5초 안에 따라감


def test_env_overrides_config():
    from hand_gesture.config import GestureConfig
    env = {"GESTURE_CONFIRM_MIN_PROB": "0.8", "GESTURE_CAMERA_DEVICE": "/dev/video2", "GESTURE_CAMERA_FPS": "15",
           "GESTURE_CONFIRM_HOLD_SECONDS_OK_SIGN": "3", "GESTURE_COLLECT_COUNT": "50",
           "GESTURE_PATHS_LANDMARKER_MODEL": "/m/hand.task", "GESTURE_SMOOTHING_ENABLED": "false"}
    c = GestureConfig.from_env(env)
    assert c.confirm.min_prob == 0.8 and c.camera.device == "/dev/video2" and c.camera.fps == 15
    assert c.confirm.hold_seconds["OK_SIGN"] == 3.0 and c.collect.count == 50 and not c.smoothing.enabled
    assert c.detector.model_path == "/m/hand.task"       # 검출기 모델은 paths를 따라감
    assert GestureConfig.from_env({"GESTURE_CAMERA_DEVICE": "2"}).camera.device == 2
    assert GestureConfig.from_env({}) == GestureConfig()


def test_env_rejects_bad_values():
    import pytest
    from hand_gesture.config import GestureConfig
    from hand_gesture.errors import ConfigError
    for env in ({"GESTURE_CONFIRM_MIN_PROB": "abc"}, {"GESTURE_CONFIRM_MIN_PROB": "2"},
                {"GESTURE_CONFIRM_HOLD_SECONDS_NOPE": "1"}, {"GESTURE_COLLECT_COUNT": "0"}):
        with pytest.raises(ConfigError):
            GestureConfig.from_env(env)


def test_camera_crop_from_env_and_validation():
    import pytest
    from hand_gesture.camera import crop_image
    from hand_gesture.config import CameraConfig, GestureConfig
    from hand_gesture.errors import ConfigError
    c = GestureConfig.from_env({"GESTURE_CAMERA_CROP_X0": "0.25", "GESTURE_CAMERA_CROP_Y1": "0.5"}).camera
    assert c.crop == (0.25, 0.0, 1.0, 0.5)
    assert CameraConfig().crop is None
    img = np.zeros((480, 640, 3), np.uint8)
    assert crop_image(img, c.crop).shape == (240, 480, 3)
    with pytest.raises(ConfigError):
        CameraConfig(crop_x0=0.6, crop_x1=0.4)
