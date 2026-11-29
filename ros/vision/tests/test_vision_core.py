"""ros/vision 핵심 클래스 시험 (카메라·로봇 없이, 합성 사진·가짜 객체)."""
import dataclasses
import sys
import warnings
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from box_roi import BoxRoi  # noqa: E402
from camera_session import CameraSession  # noqa: E402
from depth_analysis import median_depth  # noqa: E402
from detect_fruits import ScanDetector  # noqa: E402
from fruit_locator import FruitLocator  # noqa: E402
from handeye import HandEye  # noqa: E402
from scan_store import ScanStore  # noqa: E402
from settings import VisionSettings  # noqa: E402
from taught_poses import TaughtPoses  # noqa: E402

K = {"fx": 600.0, "fy": 600.0, "cx": 424.0, "cy": 240.0}


def _hand_eye():
    return HandEye(np.eye(3), np.zeros(3), K)


def _orange_scene(depth_mm=300):
    """폭 848 사진에 주황 사각형 하나 (HSV 11, 200, 200)와 같은 크기의 일정한 깊이."""
    bgr = np.zeros((480, 848, 3), np.uint8)
    hsv = np.zeros((480, 848, 3), np.uint8)
    hsv[:] = (0, 0, 40)
    hsv[200:260, 300:380] = (11, 200, 200)
    bgr = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)
    return bgr, np.full((480, 848), depth_mm, np.uint16)


@pytest.fixture
def env(tmp_path):
    poses = tmp_path / "poses.csv"
    poses.write_text("name,j1,x,y,z,rx,ry,rz\nscan_top,0,0,0,0,0,0,0\n")
    settings = dataclasses.replace(VisionSettings(), results_dir=tmp_path / "results", pose_file=poses,
                                   handeye_path=tmp_path / "none.json", floor_z=300.0, max_fruit_top=70.0)
    store = ScanStore(settings.results_dir)
    return settings, store, TaughtPoses(poses)


# --- 설정 ---------------------------------------------------------------------
def test_settings_read_env_and_reject_bad_number(monkeypatch, tmp_path):
    monkeypatch.setenv("FR5_FLOOR_Z", "-55.5")
    monkeypatch.setenv("FR5_POSE_FILE", str(tmp_path / "p.csv"))
    monkeypatch.setenv("FR5_CAMERA_INFO_TOPIC", "/cam/info")
    s = VisionSettings.from_env()
    assert s.floor_z == -55.5 and s.pose_file == tmp_path / "p.csv" and s.camera_info_topic == "/cam/info"
    monkeypatch.setenv("FR5_FLOOR_Z", "abc")
    with pytest.raises(ValueError, match="FR5_FLOOR_Z"):
        VisionSettings.from_env()


def test_settings_defaults_without_env(monkeypatch):
    for name in ("FR5_FLOOR_Z", "FR5_MAX_FRUIT_TOP", "FR5_POSE_FILE", "GLR_HANDEYE", "FR5_CAMERA_INFO_TOPIC", "FR5_YOLO_DIR"):
        monkeypatch.delenv(name, raising=False)
    s = VisionSettings.from_env()
    assert s.floor_z == -60.0 and s.max_fruit_top == 70.0 and s.pose_file.name == "taught_poses.csv"


# --- 저장소·자세 ------------------------------------------------------------------
def test_scan_store_roundtrip_and_errors(tmp_path):
    store = ScanStore(tmp_path / "r")
    color, depth = np.full((10, 12, 3), 7, np.uint8), np.arange(120, dtype=np.uint16).reshape(10, 12)
    store.save("a", color, depth)
    scan = store.load("a")
    assert (scan.color == color).all() and (scan.depth == depth).all()
    with pytest.raises(FileNotFoundError, match="사진이 없습니다"):
        store.load("none")
    store.path("a", "depth.npy").unlink()
    assert store.load("a", require_depth=False).depth is None
    with pytest.raises(FileNotFoundError, match="깊이"):
        store.load("a")


def test_taught_poses(env):
    _, _, poses = env
    assert poses.tcp("scan_top") == ([0.0, 0.0, 0.0], [0.0, 0.0, 0.0]) and poses.names() == ["scan_top"]
    with pytest.raises(KeyError, match="nope"):
        poses.tcp("nope")


# --- FruitLocator ---------------------------------------------------------------------
def test_locator_converts_pixel_to_robot_xyz(env):
    settings, store, poses = env
    bgr, depth = _orange_scene(300)
    store.save("scan_top", bgr, depth)
    found = FruitLocator(settings, store, poses, lambda w: _hand_eye()).locate("scan_top")
    p = found["orange"]
    assert p[2] == pytest.approx(300, abs=1)                                     # 깊이 = 카메라 z
    assert p[0] == pytest.approx((340 - 424) * 300 / 600, abs=3)                 # 사각형 중심 u=340
    assert p[1] == pytest.approx((230 - 240) * 300 / 600, abs=3)


def test_locator_drops_implausible_height(env):
    settings, store, poses = env
    bgr, depth = _orange_scene(900)                                              # 바닥 기준 범위(300±) 밖
    store.save("scan_top", bgr, depth)
    assert FruitLocator(settings, store, poses, lambda w: _hand_eye()).locate("scan_top") == {}


def test_locator_uses_width_specific_hand_eye_and_reports_missing(env):
    settings, store, poses = env
    seen = []
    bgr, depth = _orange_scene()
    store.save("scan_top", bgr, depth)
    FruitLocator(settings, store, poses, lambda w: seen.append(w) or _hand_eye()).locate("scan_top")
    assert seen == [848]
    loc = FruitLocator(settings, store, poses, lambda w: _hand_eye())
    with pytest.raises(FileNotFoundError):
        loc.locate("scan_top", tag="missing")
    with pytest.raises(KeyError):
        loc.locate("no_pose", tag="scan_top")


def test_locator_holes_reports_hole_up_false_for_solid_fruit(env):
    settings, store, poses = env
    bgr, depth = _orange_scene(300)
    store.save("scan_top", bgr, depth)
    out = FruitLocator(settings, store, poses, lambda w: _hand_eye()).locate_holes("scan_top")
    assert out["orange"] == {"hole_up": False}                                   # 통짜 사각형엔 구멍이 없다


# --- ScanDetector ---------------------------------------------------------------------
def test_scan_detector_run_writes_outputs_and_summary(env, capsys):
    settings, store, _ = env
    bgr, depth = _orange_scene()
    store.save("t", bgr, depth)
    summary = ScanDetector(store).run("t")
    assert summary["orange"]["hole_up"] is False and summary["orange"]["depth_mm"] == pytest.approx(300)
    assert store.path("t", "fruits.png").exists() and store.path("t", "fruits.json").exists()
    out = capsys.readouterr().out
    assert "orange" in out and "깊이    300 mm" in out and "lime    못 찾음" in out


# --- CameraSession (가짜 스트림) ---------------------------------------------------------
class _FakeStream:
    def __init__(self, settings):
        self.spins, self.destroyed, self.color, self.depth = 0, False, None, None

    def has_frames(self):
        return self.color is not None

    def spin_once(self, t=0.0):
        self.spins += 1
        if self.spins == 3:                                                       # 세 번째 spin 에 프레임이 들어온다
            self.color, self.depth = np.zeros((2, 2, 3), np.uint8), np.zeros((2, 2), np.uint16)

    def destroy_node(self):
        self.destroyed = True


def test_camera_session_lifecycle_and_snapshot():
    rclpy = SimpleNamespace(ok=lambda: False, init=lambda: calls.append("init"), shutdown=lambda: calls.append("shutdown"))
    calls = []
    with CameraSession(VisionSettings(), _FakeStream, rclpy) as cam:
        color, depth = cam.snapshot(warm_up_frames=2)
        stream = cam.stream
        assert color.shape == (2, 2, 3) and depth.shape == (2, 2) and stream.spins == 5   # 대기 3 + 워밍업 2
    assert stream.destroyed and calls == ["init", "shutdown"]


def test_camera_session_does_not_shutdown_rclpy_it_did_not_start():
    calls = []
    rclpy = SimpleNamespace(ok=lambda: True, init=lambda: calls.append("init"), shutdown=lambda: calls.append("shutdown"))
    with CameraSession(VisionSettings(), _FakeStream, rclpy):
        pass
    assert calls == []


def test_median_depth_ignores_zero_and_matches_nanmedian():
    rng = np.random.default_rng(0)
    frames = [rng.integers(0, 6, (20, 30)).astype(np.uint16) * 100 for _ in range(6)]  # 0 이 많이 섞인다
    for count in (1, 5, 6):
        stack = np.stack(frames[:count]).astype(float)
        stack[stack == 0] = np.nan
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            expected = np.nan_to_num(np.nanmedian(stack, axis=0)).astype(np.uint16)
        assert np.array_equal(median_depth(frames[:count]), expected)


def test_locate_settings_come_from_env(monkeypatch):
    monkeypatch.setenv("GLR_YOLO_MODEL", "x.pt")
    monkeypatch.setenv("FR5_YOLO_CONF", "0.7")
    monkeypatch.setenv("FR5_LOCATE_LIVE_FRAMES", "3")
    s = VisionSettings.from_env()
    assert (str(s.yolo_weights), s.yolo_conf, s.locate_live_frames, s.locate_depth_frames) == ("x.pt", 0.7, 3, 15)


def test_card_order_stops_at_first_fruit_without_taught_pose():
    from card_to_skewer import split_ready
    recipes = {"grape": {"entry": {1: "a"}}, "orange": {"entry": {1: "b", 2: "c"}}}
    assert split_ready(["grape", "lemon", "orange"], recipes, 1) == (["grape"], ["lemon"])
    assert split_ready(["orange", "grape"], recipes, 2) == (["orange"], ["grape"])
    assert split_ready(["orange", "grape"], recipes, 1) == (["orange", "grape"], [])


def test_box_roi_drops_detections_outside_kitbox():
    roi = BoxRoi.parse(VisionSettings().box_roi)
    # 11-29 scan_limo 화면(1280x720)의 검출 박스: 과일 5개는 안, 흰 판·박스 뒤 부품은 밖
    fruits = [(285, 399, 385, 501), (428, 398, 516, 513), (532, 429, 624, 523), (654, 435, 738, 533), (764, 457, 858, 554)]
    outside = [(0, 486, 88, 718), (592, 378, 710, 432)]
    assert all(roi.contains(b, 1280, 720) for b in fruits)
    assert not any(roi.contains(b, 1280, 720) for b in outside)
    assert roi.contains(tuple(v * 1.5 for v in fruits[0]), 1920, 1080)   # 해상도가 달라도 같다


@pytest.mark.parametrize("text", ["", "0.1,0.2;0.3,0.4", "0,0;2,0;1,1", "a,b;c,d;e,f"])
def test_box_roi_rejects_bad_text(text):
    with pytest.raises(ValueError):
        BoxRoi.parse(text)
