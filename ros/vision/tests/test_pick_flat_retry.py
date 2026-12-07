"""납작한 재료: 앞 테두리 각도가 허용을 넘으면 그리퍼를 최대 EDGE_RETRIES 번 고쳐 돌린다 (집기 동작은 가짜)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "kitting"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import run_kitting as R  # noqa: E402
import run_result as RR  # noqa: E402


def plan_out(x, y):
    """pick_item 계획만의 출력: 사람이 읽는 줄 + 결과 줄 (run_result)."""
    return f"  (계획만: 집기 xy ({x}, {y}) ...)\n" + RR.line({"ok": True, "mode": "plan", "xy": [x, y], "grasp_z": -58.0, "yaw": None})


def run(monkeypatch, offs):
    """offs: 첫 판단 이후 고쳐 돌릴 때마다 orient 가 돌려주는 앞 테두리 차이. 부른 rz 목록과 잡은 rz 를 돌려준다."""
    calls, grasp = [], []
    seq = iter(offs)

    def fake_orient(item, cx, cy, rz):
        calls.append(rz)
        if rz is None:
            return -100.7, 26.6, "photo"                 # 첫 판단: 많이 비뚤다
        return rz, next(seq), "photo"
    monkeypatch.setenv("FR5_HOVER_CHECK", "0")              # hover 화면 확인(카메라)은 hover_check 시험에서 따로 본다
    monkeypatch.setattr(R, "stream", lambda *a, **k: (0, plan_out(643.4, 68.6)))
    monkeypatch.setattr(R, "orient", fake_orient)
    # 이 시험은 앞 테두리 각도 고치기만 본다. 용과에도 면 판단 규칙이 생겼으니(2026-12-01) 규칙 없는 경로를 시험하려고 뺀다.
    monkeypatch.setattr(R.FC, "RULE_ITEMS", tuple(x for x in R.FC.RULE_ITEMS if x != "dragonfruit"))
    monkeypatch.setattr(R, "move_to", lambda *a, **k: None)
    monkeypatch.setattr(R.runlog, "event", lambda *a, **k: None)
    monkeypatch.setattr(R.runlog, "vision", lambda *a, **k: None)
    monkeypatch.setattr(R.P, "tray_pick_offset", lambda: (0.0, 0.0))

    def fake_tool(args, what, step, slot=None):
        if args[0] == "tray_pick_tool":
            grasp.append(args)
        return "집기 성공"
    monkeypatch.setattr(R, "tool", fake_tool)
    R.pick_flat("dragonfruit")
    return calls, grasp


def test_second_correction_lets_the_arm_pick_when_first_one_is_still_off(monkeypatch):
    calls, grasp = run(monkeypatch, [-7.4, -2.0])          # 2026-11-30 용과: 고쳐 돌린 뒤 -7.4°, 한 번 더 고치면 -2°
    assert len(grasp) == 1 and "--yaw=" in grasp[0][-1]
    assert calls[-1] == pytest.approx(-100.7 + 26.6 - 7.4)  # 마지막 확인은 두 번 고친 rz


def test_stops_after_retry_limit(monkeypatch):
    with pytest.raises(R.Stop) as e:
        run(monkeypatch, [-7.4, 6.0])
    assert e.value.code == "ORIENT_EDGE_OFF"


def test_no_extra_rotation_when_first_check_is_within_tolerance(monkeypatch):
    calls, grasp = run(monkeypatch, [3.0])
    assert len(grasp) == 1


def run_rule(monkeypatch, verdicts, skip=True):
    """규칙 재료(키위)의 면 판단: verdicts = {rz: 판단}. 부른 rz 목록과 잡은 rz 를 돌려준다."""
    calls, grasp = [], []
    monkeypatch.setenv("FR5_HOVER_CHECK", "0")
    monkeypatch.setattr(R, "SKIP_CROSS_CHECK", skip)
    monkeypatch.setattr(R, "stream", lambda *a, **k: (0, plan_out(630.0, -12.9)))

    def fake_orient(item, cx, cy, rz):
        calls.append(rz)
        r = -100.2 if rz is None else rz
        return r, 0.5, "photo"
    monkeypatch.setattr(R, "orient", fake_orient)
    monkeypatch.setattr(R, "face", lambda item, photo, rz: verdicts[round(rz, 1)])
    monkeypatch.setattr(R, "move_to", lambda *a, **k: None)
    monkeypatch.setattr(R.runlog, "event", lambda *a, **k: None)
    monkeypatch.setattr(R.runlog, "vision", lambda *a, **k: None)
    monkeypatch.setattr(R.P, "tray_pick_offset", lambda: (0.0, 0.0))
    monkeypatch.setattr(R, "tool", lambda args, what, step, slot=None: grasp.append(args) or "집기 성공")
    R.pick_flat("kiwi")
    return calls, grasp


def test_rule_item_plain_on_first_pose_skips_the_90_degree_check(monkeypatch):
    calls, grasp = run_rule(monkeypatch, {-100.2: "plain"})
    assert calls == [None]                                  # 첫 자세 한 번만 확인
    assert len(grasp) == 1 and "--yaw=-100.20" in grasp[0][-1]


def test_rule_item_pattern_on_first_pose_still_checks_90_degrees(monkeypatch):
    calls, grasp = run_rule(monkeypatch, {-100.2: "pattern", -10.2: "plain", 169.8: "plain"})
    assert calls[0] is None and len(calls) == 2             # 90° 돌린 자세 한 번 더
    assert len(grasp) == 1


def test_cross_check_can_be_turned_back_on(monkeypatch):
    calls, grasp = run_rule(monkeypatch, {-100.2: "plain", -10.2: "pattern", 169.8: "pattern"}, skip=False)
    assert len(calls) == 2 and len(grasp) == 1
