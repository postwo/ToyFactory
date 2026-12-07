"""capture_real_test.py 시험. ROS·카메라·로봇 없이 돈다: python3 -m pytest tools/test_capture_real_test.py"""
import csv
import json
import time
import zipfile
from datetime import datetime
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

import capture_real_test as C

K = np.array([[1360.0, 0, 969.0], [0, 1357.0, 572.0], [0, 0, 1]])
D = np.zeros(5)
SIZE = (1920, 1080)
SPEC = C.BoardSpec()


@pytest.fixture(scope="module")
def blocks():
    return C.BlockLibrary()


@pytest.fixture(scope="module")
def detector():
    return C.BoardDetector(SPEC)


def known_pose():
    """보드를 비스듬히 내려다보는 카메라. 보드 가운데가 시선의 0.42 m 앞."""
    rotation = cv2.Rodrigues(np.array([0.6, 0.15, 0.1]))[0]
    center = np.array([0.075, 0.1125, 0.0])
    tvec = np.array([0.01, -0.01, 0.42]) - rotation @ center
    return cv2.Rodrigues(rotation)[0].ravel(), tvec


def render(detector, rvec, tvec):
    """보드 그림을 알려진 자세의 핀홀 카메라로 찍은 것처럼 만든다."""
    px_per_m = 4000
    width, height = round(0.150 * px_per_m), round(0.225 * px_per_m)
    flat = detector.board.generateImage((width, height), marginSize=0, borderBits=1)
    pad = 60
    flat = cv2.copyMakeBorder(flat, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=255)
    rotation = cv2.Rodrigues(rvec)[0]
    to_board = np.array([[1 / px_per_m, 0, -pad / px_per_m], [0, 1 / px_per_m, -pad / px_per_m], [0, 0, 1]])
    homography = K @ np.column_stack([rotation[:, 0], rotation[:, 1], tvec]) @ to_board
    image = cv2.warpPerspective(flat, homography, SIZE, borderValue=90)
    return cv2.cvtColor(image, cv2.COLOR_GRAY2BGR)


def pose_object(rvec, tvec):
    return C.BoardPose(rvec, tvec, 0.0, np.zeros((1, 2)), np.zeros(1, int))


def truth(blocks, fruit="strawberry", posture="upright", cell=26, **extra):
    selection = C.Selection(fruit=fruit, posture=posture, cell=cell, **extra)
    rvec, tvec = known_pose()
    return C.hole_ground_truth(blocks.get(fruit), selection, SPEC, pose_object(rvec, tvec), K, D, SIZE), rvec, tvec


# ---- 블록

# Unity 의 HoleEntry_A/B 를 만들 때 Unity 메시에서 잰 값 [mm]
UNITY_ENTRIES = {"strawberry": (16.16, -15.67), "watermelon": (15.94, -15.73), "blueberry": (13.13, -12.96),
                 "dragonfruit": (14.53, -14.71), "lemon": (15.51, -15.36), "grape": (16.47, -16.08),
                 "orange": (10.59, -10.61), "pineapple": (12.27, -12.13), "kiwi": (11.06, -14.73),
                 "starfruit": (14.10, -16.63)}


@pytest.mark.parametrize("fruit", C.FRUIT_IDS)
def test_entry_heights_match_unity(blocks, fruit):
    block = blocks.get(fruit)
    assert block.entry_a * 1000 == pytest.approx(UNITY_ENTRIES[fruit][0], abs=0.03)
    assert block.entry_b * 1000 == pytest.approx(UNITY_ENTRIES[fruit][1], abs=0.03)


def test_renamed_models(blocks):
    assert blocks.get("watermelon").model == "strawberry"
    assert blocks.get("strawberry").model == "pink_strawberry"
    assert blocks.get("dragonfruit").model == "cracker"


# ---- 보드

def test_detects_known_pose(detector):
    rvec, tvec = known_pose()
    found = detector.detect(render(detector, rvec, tvec), K, D)
    assert found is not None
    assert found.tvec == pytest.approx(tvec, abs=0.001)
    assert np.degrees(np.linalg.norm(cv2.Rodrigues(found.rotation.T @ cv2.Rodrigues(rvec)[0])[0])) < 0.3
    # 위 방향은 카메라 쪽
    assert (found.rotation @ found.up_in_board) @ -found.tvec > 0


def test_no_board_in_blank_image(detector):
    assert detector.detect(np.full((1080, 1920, 3), 128, np.uint8), K, D) is None


def test_cell_centers_follow_square_size():
    assert SPEC.cell_center(1) == pytest.approx([0.0125, 0.0125, 0])
    assert SPEC.cell_center(7) == pytest.approx([0.0125, 0.0375, 0])
    assert SPEC.cell_center(54) == pytest.approx([0.1375, 0.2125, 0])
    assert C.BoardSpec(square_mm=30).cell_center(2) == pytest.approx([0.045, 0.015, 0])
    with pytest.raises(ValueError):
        SPEC.cell_center(55)


def test_cell_numbers_match_marker_board(detector):
    """칸 번호의 좌표가 OpenCV 보드의 모서리 좌표와 같은 틀을 쓴다."""
    corners = np.asarray(detector.board.getChessboardCorners())
    assert corners[0] == pytest.approx([0.025, 0.025, 0], abs=1e-6)
    assert corners[1] == pytest.approx([0.050, 0.025, 0], abs=1e-6)


# ---- 정답

def board_points(result, rvec, tvec):
    rotation = cv2.Rodrigues(rvec)[0]
    return {e["name"]: rotation.T @ (np.array(e["camera_m"]) - tvec) for e in result["entrances"]}


def test_upright_entries_stand_on_board(blocks):
    result, rvec, tvec = truth(blocks, "orange")
    block, points = blocks.get("orange"), board_points(result, rvec, tvec)
    up = pose_object(rvec, tvec).up_in_board[2]
    assert points["A"][:2] == pytest.approx(SPEC.cell_center(26)[:2])
    assert points["A"][2] * up == pytest.approx(block.entry_a - block.z_min)
    assert points["B"][2] * up == pytest.approx(block.entry_b - block.z_min)
    assert result["entrance_names_known"] and result["center_uncertainty_mm"] == 0
    assert [e["faces_camera"] for e in result["entrances"]] == [True, False]
    center = np.mean([e["camera_m"] for e in result["entrances"]], axis=0)
    assert result["hole_center_camera_m"] == pytest.approx(center)


def test_flipped_puts_a_at_bottom(blocks):
    result, rvec, tvec = truth(blocks, "kiwi", flipped=True)
    points = board_points(result, rvec, tvec)
    up = pose_object(rvec, tvec).up_in_board[2]
    assert points["A"][2] * up < points["B"][2] * up


@pytest.mark.parametrize("axis,index", [("x", 0), ("y", 1)])
def test_lying_axis_follows_board(blocks, axis, index):
    result, rvec, tvec = truth(blocks, "kiwi", "lying", axis=axis)
    block, points = blocks.get("kiwi"), board_points(result, rvec, tvec)
    difference = points["plus"] - points["minus"]
    assert difference[index] == pytest.approx(block.entry_a - block.entry_b)
    assert np.delete(difference, index) == pytest.approx([0, 0], abs=1e-9)
    assert abs(points["plus"][2]) == pytest.approx(block.half_y)
    assert not result["entrance_names_known"]
    assert result["center_uncertainty_mm"] == pytest.approx(abs(block.entry_a + block.entry_b) * 500, abs=0.01)
    camera_axis = cv2.Rodrigues(rvec)[0][:, index]
    assert abs(np.dot(result["hole_axis_camera"], camera_axis)) == pytest.approx(1)


def test_lying_on_side_is_higher_for_lemon(blocks):
    face = truth(blocks, "lemon", "lying", axis="x")[0]["block_size_mm"]["axis_height_above_board"]
    side = truth(blocks, "lemon", "lying", axis="x", resting="side")[0]["block_size_mm"]["axis_height_above_board"]
    assert face == pytest.approx(12.5, abs=0.1) and side == pytest.approx(16.05, abs=0.2)


def test_axis_has_one_sign():
    for axis in ([0.1, 0.2, 0.9], [1, 0, 0], [0, -1, 0]):
        assert C.canonical_axis(np.array(axis, float)) == pytest.approx(C.canonical_axis(-np.array(axis, float)))


# ---- 키

def press(selection, *keys):
    return [selection.handle(ord(k) if isinstance(k, str) else k, 54) for k in keys]


def test_keys_select_metadata():
    s = C.Selection()
    press(s, "8", "l", 65361, "c", "2", "6", 13)
    assert (s.fruit, s.posture, s.axis, s.cell) == ("kiwi", "lying", "x", 26)
    press(s, 2490368)
    assert s.axis == "y" and s.missing() == []
    press(s, "u")
    assert s.axis is None
    assert press(s, 13, "z", "q") == ["capture", "undo", "quit"]


def test_cell_input_rejects_out_of_range_and_does_not_pick_fruit():
    s = C.Selection(fruit="kiwi")
    press(s, "c", "9", "9", 13)
    assert s.cell is None and s.fruit == "kiwi" and "1-54" in s.message
    press(s, "c", "5", 27)
    assert s.cell is None and s.cell_input is None


def test_missing_lists_what_is_needed():
    assert C.Selection(fruit="kiwi", posture="lying", cell=1).missing() == ["axis(arrows)"]
    assert C.Selection(free=True).missing() == []


# ---- 영상 안정, 저장, 전체 흐름

class FakeSource:
    def __init__(self, image, depth=True):
        self.image, self.count, self.joint = image, 0, 0.0
        self.depth = np.full(image.shape[:2], 400, np.uint16) if depth else None
        self.info = C.CameraInfo(SIZE[0], SIZE[1], K, D, "plumb_bob", "camera_color_optical_frame")
        self.description = {"camera_domain": 87}
        self.now = 100.0
        self.joints_on = True

    def latest(self):
        self.count += 1
        frame = C.Frame(self.image.copy(), self.count / 30, self.now, self.depth)
        joints = C.Joints([f"j{i}" for i in range(1, 7)], [self.joint] * 6, self.count / 30, self.now)
        return frame, self.info, joints if self.joints_on else None


def run(app, source, steps=14):
    view = None
    for _ in range(steps):
        source.now += 0.1
        view = app.step(source.now)
    return view


def make_app(tmp_path, blocks, detector, image=None):
    rvec, tvec = known_pose()
    source = FakeSource(render(detector, rvec, tvec) if image is None else image)
    return C.App(source, blocks, SPEC, detector, C.CaptureStore(tmp_path)), source


def select(app, *keys):
    for key in keys:
        app.key(ord(key) if isinstance(key, str) else key)


def test_capture_writes_all_files(tmp_path, blocks, detector):
    app, source = make_app(tmp_path, blocks, detector)
    select(app, "6", "u", "c", "2", "6", 13, 13)
    view = run(app, source)
    assert app.note.startswith("saved"), app.note
    assert view.shape == (720 + 92, 1280, 3)
    (folder, meta), = app.store.captures()
    assert sorted(p.name for p in folder.iterdir()) == ["color.png", "depth.png", "label_check.png", "meta.json"]
    assert cv2.imread(str(folder / "depth.png"), cv2.IMREAD_UNCHANGED).dtype == np.uint16
    assert (cv2.imread(str(folder / "color.png")) == source.image).all()
    assert (cv2.imread(str(folder / "label_check.png")) != source.image).any()
    assert meta["fruit"] == "orange" and meta["posture"] == "upright" and meta["cell"] == 26
    assert meta["board"]["detected"] and len(meta["joints"]["position_rad"]) == 6
    assert meta["ground_truth"]["entrances"][0]["in_image"]
    assert meta["source"]["camera_domain"] == 87
    assert app.progress["fruits"]["orange"] == {"upright": 1, "lying": 0}


def test_not_saved_without_selection(tmp_path, blocks, detector):
    app, source = make_app(tmp_path, blocks, detector)
    select(app, 13)
    run(app, source)
    assert app.note.startswith("not saved") and app.store.captures() == []


def test_not_saved_without_board_but_free_mode_saves(tmp_path, blocks, detector):
    blank = np.full((1080, 1920, 3), 128, np.uint8)
    app, source = make_app(tmp_path, blocks, detector, blank)
    select(app, "6", "u", "c", "1", 13, 13)
    run(app, source)
    assert app.note == "not saved: board not detected"
    select(app, "f", 13)
    run(app, source)
    (folder, meta), = app.store.captures()
    assert meta["free_mode"] and meta["ground_truth"] is None and meta["fruit"] is None
    assert not meta["board"]["detected"] and not (folder / "label_check.png").exists()


def test_not_saved_while_image_moves(tmp_path, blocks, detector):
    app, source = make_app(tmp_path, blocks, detector)
    select(app, "f", 13)
    run(app, source, 3)
    cv2.circle(source.image, (900, 500), 90, (60, 90, 200), -1)     # 손이 들어옴
    run(app, source)
    assert "moving" in app.note and app.store.captures() == []


def test_not_saved_while_joints_change_or_missing(tmp_path, blocks, detector):
    app, source = make_app(tmp_path, blocks, detector)
    select(app, "f", 13)
    run(app, source, 3)
    source.joint = 0.01
    run(app, source)
    assert "joints are changing" in app.note
    source.joints_on = False
    select(app, 13)
    run(app, source)
    assert "no joint states" in app.note and app.store.captures() == []


def test_undo_export_and_progress(tmp_path, blocks, detector):
    app, source = make_app(tmp_path, blocks, detector)
    select(app, "8", "l", 65362, "c", "9", 13, 13)
    run(app, source)
    select(app, 13)
    run(app, source)
    assert app.progress["fruits"]["kiwi"]["lying"] == 2
    select(app, "z")
    assert app.progress["fruits"]["kiwi"]["lying"] == 1
    summary, archive = app.store.export(datetime(2026, 11, 30, 9, 0, 0))
    rows = list(csv.DictReader(summary.open(encoding="utf-8-sig")))
    assert len(rows) == 1 and rows[0]["fruit"] == "kiwi" and rows[0]["p1_name"] == "plus"
    names = zipfile.ZipFile(archive).namelist()
    assert "summary.csv" in names and len(names) == 5 and not any("_cancelled" in n for n in names)
    # 새로 시작해도 이전 저장분을 세고, 번호가 겹치지 않는다
    again, source2 = make_app(tmp_path, blocks, detector)
    assert again.progress["fruits"]["kiwi"]["lying"] == 1
    select(again, "f", 13)
    run(again, source2)
    numbers = sorted(folder.name.split("_")[0] for folder, _ in again.store.captures())
    assert numbers == ["0001", "0003"]
    assert again.store.undo() is not None and again.store.undo() is None


def test_export_empty(tmp_path):
    assert C.CaptureStore(tmp_path).export(datetime.now()) is None


def test_check_reports_missing_joints(detector, capsys):
    rvec, tvec = known_pose()
    source = FakeSource(render(detector, rvec, tvec))
    ticks = iter(np.arange(0, 10, 0.5))
    assert C.check_streams(source, detector, 3.0, clock=lambda: next(ticks), sleep=lambda _: None)
    source.joints_on = False
    ticks = iter(np.arange(0, 10, 0.5))
    assert not C.check_streams(source, detector, 3.0, clock=lambda: next(ticks), sleep=lambda _: None)
    assert "[없음] 관절값" in capsys.readouterr().out


def test_decode_ros_images():
    rgb = np.zeros((2, 3, 3), np.uint8)
    rgb[..., 0] = 200
    msg = SimpleNamespace(encoding="rgb8", height=2, width=3, step=9, data=rgb.tobytes())
    assert C.decode_image(msg)[0, 0].tolist() == [0, 0, 200]
    depth = np.array([[1, 2], [3, 400]], np.uint16)
    msg = SimpleNamespace(encoding="16UC1", height=2, width=2, step=4, data=depth.tobytes(), is_bigendian=0)
    assert (C.decode_image(msg) == depth).all()


def test_domain_defaults(monkeypatch):
    monkeypatch.setenv("ROS_DOMAIN_ID", "1")
    assert C.parse_args([]).domains == [87, 1, 0]
    monkeypatch.setenv("ROS_DOMAIN_ID", "42")
    assert C.parse_args([]).domains == [87, 1, 0, 42]
