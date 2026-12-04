"""skewer_run: 계산과 순서를 가짜 로봇·가짜 웹캠으로 본다 (실물 없음)."""
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
import yaml

SIDE = Path(__file__).resolve().parents[1] / "side_view"
sys.path.insert(0, str(SIDE))
sys.path.insert(0, str(SIDE.parent))

import skewer_run as run  # noqa: E402
from handeye import HandEye  # noqa: E402
from robot import RobotStop, parse_gripper, parse_status  # noqa: E402

CONFIG = yaml.safe_load((SIDE / "run.yaml").read_text(encoding="utf-8"))
SIDE_CONFIG = yaml.safe_load((SIDE / "config.yaml").read_text(encoding="utf-8"))


def test_rightmost_slot_uses_flipped_wrist():
    x, y, rpy = run.pick_target([-468.4, -706.7], CONFIG["pick"])
    assert (round(x, 1), round(y, 1)) == (-465.3, -699.7)
    assert rpy == CONFIG["pick"]["flipped"]["rpy"]
    assert run.pick_target([-466.0, -665.0], CONFIG["pick"])[2] == CONFIG["pick"]["normal"]["rpy"]


def test_y_correction_matches_measured_case():
    # 맞은 상태(du_target_px)에서 벗어난 만큼만 옮긴다. 12-03: 실측 -11.6 px 은 이미 맞은 것
    target = CONFIG["insert"]["du_target_px"]
    assert run.y_correction(target - 5.1, CONFIG["insert"]) == pytest.approx(-1.5, abs=0.01)
    assert run.y_correction(-11.6, CONFIG["insert"]) == 0.0


def test_status_and_gripper_parsing():
    status = parse_status("TCP 위치 [mm]: x -1.5, y 2.0, z 3.0\n상태: 모드 자동, 운동 상태 1 (1 정지), 고장 코드 0/0, 공구 좌표계 2")
    assert status.auto and status.fault == "0/0" and status.xyz == (-1.5, 2.0, 3.0)
    assert parse_gripper("동작 완료 상태    : 오류 0, 상태 2\n현재 위치 [%]     : 59 (오류 0)") == (2, 59)
    with pytest.raises(RobotStop):
        parse_status("연결 실패")


def test_projection_is_inverse_of_to_base():
    hand_eye = HandEye.load(width=1280)
    tcp = [-815.37, -188.33, 397.11, -161.05, 4.67, 106.12]
    point = hand_eye.to_base(836.0, 499.0, 420.0, tcp[:3], tcp[3:])
    assert np.allclose(run.rods.project(hand_eye, point, tcp), [836.0, 499.0], atol=0.01)


class FakeRobot:
    def __init__(self):
        self.moves, self.grips = [], []

    def check_holding(self):
        return 60

    def move(self, x, y, z, rpy, vel):
        self.moves.append((round(x, 1), round(y, 1), z))

    def goto(self, pose, vel):
        self.moves.append(pose)

    def check(self):    # 마지막으로 보낸 자리
        return SimpleNamespace(xyz=next(m for m in reversed(self.moves) if isinstance(m, tuple)))

    def grip(self, percent, force=30):
        self.grips.append(percent)


class FakeWebcam:
    tip = (975, 145)

    def __init__(self, push=0, du=-5.1):
        self.push, self.du, self.calls = push, du, 0

    def frame(self):
        return None

    def hole_offset(self, near=None):
        return (self.du, 950.0, 70.0)

    def rod_push(self, reference, current, patch):
        self.calls += 1
        return (self.push if self.calls > 2 else 0), 0, 0.97


def make_run(webcam, answers, monkeypatch):
    monkeypatch.setattr(run.time, "sleep", lambda seconds: None)
    replies = iter(answers)
    monkeypatch.setattr(run, "ask", lambda message: next(replies))
    program = run.SkewerRun.__new__(run.SkewerRun)
    program.c, program.pick, program.insert, program.speed = CONFIG, CONFIG["pick"], CONFIG["insert"], CONFIG["speed"]
    program.target = SIDE_CONFIG["skewer_target"][1]
    program.robot, program.webcam = FakeRobot(), webcam
    return program


def test_insert_goes_once_to_fine_height_and_releases_after_confirm(monkeypatch):
    program = make_run(FakeWebcam(du=CONFIG["insert"]["du_target_px"] - 5.1), ["", "", "a", "ok", "", ""], monkeypatch)
    program.insert_fruit([-682.5, -274.2])
    # 1번까지 직행: scan_limo 는 놓고 돌아올 때 마지막 한 번만
    assert [m for m in program.robot.moves if not isinstance(m, tuple)] == ["scan_limo"]
    assert program.robot.moves[0][2] == 250 and program.robot.moves[-1] == "scan_limo"
    heights = [m[2] for m in program.robot.moves if isinstance(m, tuple)]
    # 위 250 -> 200(보정) -> 200 -> 173, 수동 보정 때 184 로 올라갔다 173, 168, 놓고 250
    assert heights == [250, 200, 200, 173, 184, 184, 173, 168, 250]
    assert program.robot.moves[-2][1] == pytest.approx(-276.7, abs=0.11)   # 웹캠 -1.5, 키 -1
    assert program.robot.grips == [100]


def test_auto_mode_holds_at_fine_height(monkeypatch):
    # 자동 실행은 정렬을 확인할 수 없으므로 173 에서 잡은 채 멈춘다
    program = make_run(FakeWebcam(du=CONFIG["insert"]["du_target_px"]), ["", ""], monkeypatch)
    monkeypatch.setattr(run, "AUTO", True)
    with pytest.raises(RobotStop, match="눈으로 확인"):
        program.insert_fruit([-682.5, -274.2])
    assert program.robot.moves[-1][2] == CONFIG["insert"]["fine_z"]
    assert program.robot.grips == []


def test_pushed_rod_stops_without_opening(monkeypatch):
    program = make_run(FakeWebcam(push=9), ["", "", "ok", ""], monkeypatch)
    with pytest.raises(RobotStop, match="밀렸"):
        program.insert_fruit([-682.5, -274.2])
    assert program.robot.grips == []


class PhotoWebcam(FakeWebcam):
    """팔이 간 자리와 높이에 따라 구멍이 실측대로 움직이는 웹캠. 맞는 자리는 시작에서 drift(z) mm 떨어져 있다."""

    def __init__(self, robot_ref, ref, seen=True, drift=lambda z: (2.0, -1.5), lowest_seen=0.0):
        super().__init__()
        self.lowest_seen = lowest_seen
        self.robot_ref, self.ref, self.seen, self.drift = robot_ref, ref, seen, drift

    def hole_offset(self, count=5, near=None, white=False):
        x, y, z = self.robot_ref.moves[-1]
        if not self.seen or z < self.lowest_seen:
            return None
        path = np.array(sorted(self.ref["path"]))
        at_z = np.array([np.interp(z, path[:, 0], path[:, 1]), np.interp(z, path[:, 0], path[:, 2])])
        off = np.array(self.ref["px_per_mm"]) @ (np.array([x, y]) - (np.array(self.ref["xy"]) + self.drift(z)))
        return (0.0, *(at_z + off))


def photo_run(monkeypatch, fruit="starfruit", **camera):
    program = make_run(FakeWebcam(), ["", ""], monkeypatch)
    program.photo, program.fruit = SIDE_CONFIG["skewer_fruit"], fruit
    program.webcam = PhotoWebcam(program.robot, program.photo[fruit], **camera)
    monkeypatch.setattr(run, "AUTO", True)
    monkeypatch.setattr(run, "ask", lambda message: "")
    return program


def test_photo_insert_matches_then_releases(monkeypatch):
    program = photo_run(monkeypatch)
    start = program.photo["starfruit"]["xy"]
    program.insert_fruit([-681.5, -274.1])
    moves = [m for m in program.robot.moves if isinstance(m, tuple)]
    assert program.robot.grips == [100] and program.robot.moves[-1] == "scan_limo"
    released = moves[-2]
    assert released[2] == CONFIG["insert"]["photo_final_z"][-1] == 168.0
    assert released[:2] == pytest.approx((start[0] + 2.0, start[1] - 1.5), abs=0.11)


def test_photo_match_corrects_near_rod_only_after_lifting(monkeypatch):
    # 180 에서야 1.5 mm 어긋남이 보이면, 184 로 올라가 옮긴 뒤 다시 180 으로 내려온다
    program = photo_run(monkeypatch, drift=lambda z: (1.5, 0.0) if z <= 180.0 else (0.0, 0.0))
    program.insert_fruit([-681.5, -274.1])
    moves = program.robot.moves
    lifted = [i for i, m in enumerate(moves) if isinstance(m, tuple) and m[2] == CONFIG["insert"]["lift_to_shift_z"]]
    assert len(lifted) == 2 and moves[lifted[0]][0] != moves[lifted[1]][0]
    assert moves[lifted[0] - 1][2] == 180.0 and moves[lifted[1] + 1] == (moves[lifted[1]][0], moves[lifted[1]][1], 180.0)


def test_photo_match_without_hole_does_not_descend(monkeypatch):
    program = photo_run(monkeypatch, seen=False)
    with pytest.raises(RobotStop, match="못 찾았습니다"):
        program.insert_fruit([-681.5, -274.1])
    assert program.robot.moves[-1][2] == CONFIG["insert"]["measure_z"] and program.robot.grips == []


def test_white_fruit_hidden_below_verify_height_still_inserts(monkeypatch):
    # 용과: 183 까지만 구멍이 보인다. 거기서 맞았으면 막대 밀림만 보며 꽂는다
    program = photo_run(monkeypatch, fruit="dragonfruit", lowest_seen=183.0)
    program.insert_fruit([-681.5, -274.1])
    assert program.robot.grips == [100]


def test_never_verified_near_rod_holds(monkeypatch):
    program = photo_run(monkeypatch, lowest_seen=186.0)
    with pytest.raises(RobotStop, match="확인하지 못했습니다"):
        program.insert_fruit([-681.5, -274.1])
    assert program.robot.grips == [] and program.robot.moves[-1][2] == 180.0


def test_fruit_without_own_reference_uses_default(monkeypatch):
    program = photo_run(monkeypatch, fruit="strawberry")
    program.fruit = "lemon"
    program.insert_fruit([-681.5, -274.1])
    assert program.robot.grips == [100] and program.robot.moves[-1] == "scan_limo"


def pushing(program, times):
    """168 에서 times 번 막대가 (-3, -5) px 밀리는 웹캠."""
    left = [times]

    def rod_push(reference, current, patch):
        last = program.robot.moves[-1]
        if last[2] == 168.0 and left[0]:
            left[0] -= 1
            return -3, -5, 0.97
        return 0, 0, 0.97

    program.webcam.rod_push = rod_push


def test_pushed_rod_is_corrected_and_inserted(monkeypatch):
    program = photo_run(monkeypatch)
    pushing(program, 1)
    program.insert_fruit([-681.5, -274.1])
    moves = [m for m in program.robot.moves if isinstance(m, tuple)]
    low = [m for m in moves if m[2] == 168.0]
    assert len(low) == 2 and low[1][0] > low[0][0] and low[1][1] < low[0][1]    # 12-03 스타푸르트: x +, y -
    assert program.robot.grips == [100]


def test_rod_still_pushed_holds_above_rod(monkeypatch):
    program = photo_run(monkeypatch)
    pushing(program, 9)
    with pytest.raises(RobotStop, match="밀"):
        program.insert_fruit([-681.5, -274.1])
    assert program.robot.grips == [] and program.robot.moves[-1][2] == CONFIG["insert"]["lift_to_shift_z"]


def test_pick_detection_needs_exactly_one_confident_match():
    hit = {"fruit": "grape", "hole_xyz": [1.0, 2.0, 3.0], "yolo_conf": 0.9}
    assert run.pick_detection("grape", [hit, {**hit, "yolo_conf": 0.45}]) is hit
    for found in ([], [hit, hit], [{**hit, "hole_xyz": None}]):
        with pytest.raises(RobotStop, match="하나로"):
            run.pick_detection("grape", found)


def test_pick_detection_drops_hole_far_from_top():
    # 12-03 포도: 구멍 깊이를 잘못 읽어 150 mm 옆
    bad = {"fruit": "grape", "hole_xyz": [-313.1, -513.9, 3.0], "xyz": [-467.6, -561.0, 118.0], "yolo_conf": 0.9}
    with pytest.raises(RobotStop, match="하나로"):
        run.pick_detection("grape", [bad])


def test_wrong_hole_x_is_retaken_then_estimated(monkeypatch):
    # 12-04 파인애플: 구멍을 윗면에서 x 13.7 mm 옆으로 잡는다
    bad = {"fruit": "pineapple", "hole_xyz": [-449.5, -560.0, 96.4], "xyz": [-463.2, -565.9, 106.7], "yolo_conf": 0.9}
    good = {**bad, "hole_xyz": [-455.3, -566.0, 106.0]}
    scans = iter([[bad], [good]])
    monkeypatch.setattr(run, "scan_once", lambda: next(scans))
    assert run.detect_fruit("pineapple") == good
    monkeypatch.setattr(run, "scan_once", lambda: [bad])
    found = run.detect_fruit("pineapple")
    assert found["hole_from"] == "estimate" and found["hole_xyz"][:2] == [-457.7, -565.9]


def test_rod2_goes_via_midpoint_and_releases(monkeypatch):
    program = photo_run(monkeypatch, fruit="strawberry")
    program.target, program.photo = SIDE_CONFIG["skewer_target"][2], SIDE_CONFIG["skewer_fruit_rod2"]
    program.webcam = PhotoWebcam(program.robot, program.photo["strawberry"])
    program.insert_fruit(program.target["xy"])
    moves = [m for m in program.robot.moves if isinstance(m, tuple)]
    assert moves[0][:2] == pytest.approx(tuple(program.target["via_xy"]), abs=0.06) and program.robot.grips == [100]


def test_preflight_checks_rods_and_fruits():
    rng = np.random.default_rng(3)
    reference = (rng.random((720, 1280, 3)) * 255).astype(np.uint8)
    check = CONFIG["preflight"]
    assert run.rod_problems(reference, reference.copy(), check, [1, 2]) == []
    moved = np.roll(reference, 12, axis=1)
    assert any("막대 끝" in p for p in run.rod_problems(reference, moved, check, [1]))
    covered = reference.copy()
    covered[430:600, 960:1090] = 0
    assert ["과일이 남아" in p for p in run.rod_problems(reference, covered, check, [1])] == [True]
    seen = [{"fruit": "grape", "yolo_conf": 0.9}, {"fruit": "lemon", "yolo_conf": 0.3}]
    assert run.missing_fruits(["grape", "lemon"], seen) == ["lemon"]


def test_plan_groups_keeps_order_and_rod():
    assert run.plan_groups("strawberry,lemon,grape@2, kiwi@2,orange", 1) == [(1, ["strawberry", "lemon"]), (2, ["grape", "kiwi"]), (1, ["orange"])]
    with pytest.raises(RobotStop):
        run.plan_groups("kiwi@3", 1)


def test_hole_is_estimated_only_when_fruit_is_unique():
    kiwi = {"fruit": "kiwi", "hole_xyz": None, "xyz": [-458.3, -561.4, 107.5], "yolo_conf": 0.9}
    assert run.estimate_hole("kiwi", [kiwi], RobotStop("x"))["hole_xyz"] == [-452.8, -561.4, 107.5]
    for found in ([], [kiwi, kiwi]):
        with pytest.raises(RobotStop):
            run.estimate_hole("kiwi", found, RobotStop("x"))


def test_pick_point_uses_top_y_when_hole_y_is_off():
    # 12-03 실측: 딸기(틀림)와 포도(정상)
    pick = CONFIG["pick"]
    assert run.corrected_hole([-471.8, -615.8, 117.0], [-477.5, -607.2, 116.7], pick) == [-471.8, -607.2, 117.0]
    assert run.corrected_hole([-471.8, -561.4, 123.7], [-478.1, -563.2, 117.7], pick) == [-471.8, -561.4, 123.7]


def test_refuses_to_start_low():
    with pytest.raises(RobotStop, match="낮습니다"):
        run.check_start_height(171.4, CONFIG["start_min_z"])
    run.check_start_height(296.8, CONFIG["start_min_z"])


def test_only_blueberry_is_grasped_lower():
    assert run.grasp_height("blueberry", CONFIG["pick"]) == 80
    assert run.grasp_height("orange", CONFIG["pick"]) == CONFIG["pick"]["grasp_z"] == 82


def test_dashboard_events_for_skewer():
    import json
    sent = []
    run.SE.start(lambda: (sent.append, lambda: None))
    run.SE.emit("SKEWERING")
    run.SE.emit("ITEM_SKEWERED", fruit="strawberry")
    run.SE.stop()
    assert [json.loads(s) for s in sent] == [
        {"code": "SKEWERING", "round": 1}, {"code": "ITEM_SKEWERED", "round": 1, "fruit": "strawberry"}]


@pytest.mark.parametrize("xyz", [(-682.0, -275.0, 178.0), (-640.0, -275.0, 186.0)])
def test_resume_refuses_when_touching_rod_or_away_from_it(xyz):
    """이어서 꽂기는 막대에 닿기 전 높이에서, 막대 위에 있을 때만 한다."""
    stub = SimpleNamespace(
        photo={"lemon": {"xy": [-682.35, -274.81], "rpy": [180, 0, 90]}},
        insert={"photo_verify_z": 183, "measure_z": 200, "photo_shift_max_mm": 12},
        robot=SimpleNamespace(check=lambda: SimpleNamespace(xyz=xyz), check_holding=lambda: 60),
    )
    with pytest.raises(RobotStop):
        run.SkewerRun.resume(stub, "lemon")


def test_detect_failure_is_retried_once_but_rod_push_is_not(monkeypatch):
    """구멍 검출 실패는 올라가서 한 번 더 하고, 막대 밀림 멈춤은 바로 멈춘다."""
    assert issubclass(run.DetectStop, RobotStop)
    monkeypatch.setattr(run, "AUTO", True)
    for error, expected in ((run.DetectStop("안 보임"), 2), (RobotStop("밀림"), 1)):
        calls = []

        def insert(*args, error=error):
            calls.append(args)
            if len(calls) == 1:
                raise error

        stub = SimpleNamespace(
            fruit="lemon", photo={"lemon": {"xy": [-682.0, -275.0], "rpy": [180, 0, 90]}}, target={},
            insert={"travel_z": 250, "measure_z": 200}, speed={"travel": 20, "approach": 20},
            webcam=SimpleNamespace(frame=lambda: None), _monitor=lambda reference: None, _insert_by_photo=insert,
            robot=SimpleNamespace(move=lambda *a: None, check_holding=lambda: 60,
                                  check=lambda: SimpleNamespace(xyz=(-682.0, -275.0, 186.0))),
        )
        if expected == 2:
            run.SkewerRun.insert_fruit(stub, (-682.0, -275.0))
        else:
            with pytest.raises(RobotStop):
                run.SkewerRun.insert_fruit(stub, (-682.0, -275.0))
        assert len(calls) == expected


def test_hole_hidden_at_one_height_is_found_after_looking_from_above(monkeypatch):
    """한 높이에서 안 보이면 올라갔다 내려와 다시 보고 계속 꽂는다."""
    program = photo_run(monkeypatch)
    seen, missed = program.webcam.hole_offset, [3]      # 190 에서 세 번 연속 놓침

    def flaky(**kwargs):
        if program.robot.moves[-1][2] == 190.0 and missed[0]:
            missed[0] -= 1
            return None
        return seen(**kwargs)

    program.webcam.hole_offset = flaky
    program.insert_fruit([-681.5, -274.1])
    heights = [m[2] for m in program.robot.moves if isinstance(m, tuple)]
    assert 200.0 in heights[heights.index(190.0):] and program.robot.grips == [100]


@pytest.mark.parametrize("profile, shift", [("morning", (0.5, 0.5)), ("night", (0.0, 0.0))])
def test_light_profile_shifts_pineapple_before_the_final_descent(monkeypatch, profile, shift):
    finals = {}
    for name in ("night", profile):
        monkeypatch.setenv("FR5_LIGHT_PROFILE", name)
        program = photo_run(monkeypatch, fruit="pineapple")
        program.insert_fruit([-681.5, -274.1])
        released = [m for m in program.robot.moves if isinstance(m, tuple)][-2]
        finals[name] = np.array(released[:2], float)
        assert program.robot.grips == [100]
    assert np.allclose(finals[profile] - finals["night"], shift, atol=0.05)
