"""skewer_run: 계산과 순서를 가짜 로봇·가짜 웹캠으로 본다 (실물 없음)."""
import sys
from pathlib import Path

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

    def check(self):
        return None

    def check_holding(self):
        return 60

    def move(self, x, y, z, rpy, vel):
        self.moves.append((round(x, 1), round(y, 1), z))

    def goto(self, pose, vel):
        self.moves.append(pose)

    def grip(self, percent, force=30):
        self.grips.append(percent)


class FakeWebcam:
    tip = (975, 145)

    def __init__(self, push=0, du=-5.1):
        self.push, self.du, self.calls = push, du, 0

    def frame(self):
        return None

    def hole_offset(self):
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
