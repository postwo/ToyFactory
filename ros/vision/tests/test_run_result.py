"""결과 한 줄(run_result)로 하위 스크립트 → run_kitting → 실행기에 결과·원인 코드를 넘기는지 (로봇·ROS 없이)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "kitting"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import arm  # noqa: E402
import run_result as RR  # noqa: E402


def test_parse_takes_last_unindented_line():
    out = "\n".join([RR.line({"ok": True, "n": 1}), "    " + RR.line({"ok": False, "code": "X"}), "끝",
                     RR.line({"ok": True, "n": 2})])
    assert RR.parse(out) == {"ok": True, "n": 2}
    assert RR.parse("    " + RR.line({"ok": True})) is None        # 들여 쓴 줄(하위 스크립트 출력)은 읽지 않는다
    assert RR.parse("@@RESULT {깨짐") is None
    assert RR.parse("결과 없음") is None


def test_failure_codes():
    assert RR.failure(arm.Stop("어긋남", "HOVER_OFF")) == {"ok": False, "code": "HOVER_OFF", "reason": "어긋남"}
    assert RR.failure(SystemExit("카메라 영상이 안 옵니다"))["code"] == "UNEXPECTED_EXIT"
    assert RR.failure(SystemExit(1))["reason"] == "하위 단계가 종료했습니다"
    assert RR.failure(KeyError("x"))["code"] == "UNEXPECTED_ERROR"


# ---------------------------------------------------------------- run_kitting 이 하위 결과를 읽는다
def test_pick_ball_keeps_the_childs_stop_code(monkeypatch):
    import run_kitting as R
    out = "[멈춤] 포도 를 찾지 못했습니다.\n" + RR.line({"ok": False, "code": "VISION_NOT_FOUND", "reason": "grape 를 찾지 못했습니다."})
    monkeypatch.setattr(R, "stream", lambda *a, **k: (1, out))
    with pytest.raises(R.Stop) as e:
        R.pick_ball("grape")
    assert e.value.code == "VISION_NOT_FOUND"               # 전에는 PICK_FAILED 로 뭉개졌다


def test_pick_ball_grasp_unconfirmed_and_success(monkeypatch):
    import run_kitting as R
    monkeypatch.setattr(R, "stream", lambda *a, **k: (0, RR.line({"ok": False, "code": "GRASP_UNCONFIRMED", "reason": "확인 못 함"})))
    with pytest.raises(R.Stop) as e:
        R.pick_ball("grape")
    assert e.value.code == "GRASP_UNCONFIRMED"
    monkeypatch.setattr(R, "stream", lambda *a, **k: (0, RR.line({"ok": True, "mode": "grasp", "xy": [1, 2], "yaw": -109.3})))
    R.pick_ball("grape")


def test_missing_result_line_falls_back_to_motion_stopped(monkeypatch):
    import run_kitting as R
    monkeypatch.setattr(R, "stream", lambda *a, **k: (1, "    [실패] 반환 코드 186\nTraceback ..."))
    with pytest.raises(R.Stop) as e:
        R.pick_ball("grape")
    assert e.value.code == "MOTION_STOPPED"


def test_orient_reads_rz_edge_and_photo(monkeypatch):
    import run_kitting as R
    monkeypatch.setattr(R, "stream", lambda *a, **k: (0, RR.line({"ok": True, "rz": -12.7, "edge_off": None, "photo": "/p.npz"})))
    assert R.orient("orange", 600.0, -50.0, None) == (-12.7, None, "/p.npz")


def cross_check(monkeypatch, second_code):
    """키위(규칙 재료): 첫 자세가 무늬 → 90° 돌린 확인. 첫 후보가 second_code 로 실패하게 한다. 부른 rz 목록."""
    import run_kitting as R
    calls = []

    def fake_orient(item, cx, cy, rz):
        calls.append(rz)
        if rz is None:
            return -100.2, 0.5, "photo_a"
        if len(calls) == 2:
            raise R.Stop("확인 자세 실패", second_code)
        return rz, 0.5, "photo_b"
    monkeypatch.setenv("FR5_HOVER_CHECK", "0")
    monkeypatch.setattr(R, "stream", lambda *a, **k: (0, RR.line({"ok": True, "mode": "plan", "xy": [630.0, -12.9]})))
    monkeypatch.setattr(R, "orient", fake_orient)
    monkeypatch.setattr(R, "face", lambda item, photo, rz: "pattern" if photo == "photo_a" else "plain")
    monkeypatch.setattr(R, "move_to", lambda *a, **k: None)
    monkeypatch.setattr(R.runlog, "event", lambda *a, **k: None)
    monkeypatch.setattr(R.runlog, "vision", lambda *a, **k: None)
    monkeypatch.setattr(R.P, "tray_pick_offset", lambda: (0.0, 0.0))
    monkeypatch.setattr(R, "tool", lambda args, what, step, slot=None: "집기 성공")
    R.pick_flat("kiwi")
    return calls


def test_cross_check_tries_other_side_only_when_unreachable(monkeypatch):
    assert len(cross_check(monkeypatch, "UNREACHABLE")) == 3


def test_cross_check_does_not_move_again_after_estop(monkeypatch):
    import run_kitting as R
    with pytest.raises(R.Stop) as e:
        cross_check(monkeypatch, "MOTION_STOPPED")
    assert e.value.code == "MOTION_STOPPED"                 # 전에는 반대쪽으로 다시 움직이려 했다


# ---------------------------------------------------------------- 하위 스크립트가 결과 줄을 찍는다
def test_orient_check_emits_stop_code(monkeypatch, capsys):
    import orient_check as O

    def boom(*a):
        raise arm.Stop("확인 자세 실패 (종료 코드 1): 닿지 않음 (움직이지 않음)", "UNREACHABLE")
    monkeypatch.setattr(O, "run", boom)
    assert O.main(["orange", "600", "-50", "--confirm-motion"]) == 1
    assert RR.parse(capsys.readouterr().out)["code"] == "UNREACHABLE"


def test_orient_check_emits_success(monkeypatch, capsys):
    import orient_check as O
    monkeypatch.setattr(O, "run", lambda *a: {"ok": True, "rz": -33.7, "edge_off": 1.2, "photo": "/k.npz", "seen": True})
    assert O.main(["kiwi", "600", "-50", "--rz=-33.7", "--confirm-motion"]) == 0
    assert RR.parse(capsys.readouterr().out)["rz"] == -33.7


def test_pick_item_emits_stop_code(monkeypatch, tmp_path, capsys):
    import pick_item as P
    monkeypatch.setattr(sys, "argv", ["pick_item.py", "grape", "--confirm-motion"])
    monkeypatch.setattr(P.F, "results_dir", lambda: tmp_path)
    monkeypatch.setattr(P.F, "load_refs", lambda: {})
    monkeypatch.setattr(P.B, "load_ref", lambda: {})
    monkeypatch.setattr(P.runlog, "event", lambda *a, **k: None)

    def no_robot(*a, **k):
        raise arm.Stop("관절 각도를 읽지 못했습니다", "RPC_READ_FAIL")
    monkeypatch.setattr(P, "read_joints", no_robot)
    with pytest.raises(SystemExit):
        P.main()
    assert RR.parse(capsys.readouterr().out) == {"ok": False, "code": "RPC_READ_FAIL", "reason": "관절 각도를 읽지 못했습니다"}


# ---------------------------------------------------------------- run_kitting 만 멈춤 신호를 받았을 때
def test_stream_passes_interrupt_to_child_and_keeps_its_output(tmp_path, capsys):
    """실행기는 run_kitting 에만 SIGINT 를 보낸다 → run_kitting 이 하위 스크립트에 넘기고 그 정리 출력·결과 줄까지 받는다."""
    import os
    import signal
    import threading
    import run_kitting as R
    child = tmp_path / "fake_pick.py"
    child.write_text(
        "import time\n"
        "print('집기 중', flush=True)\n"
        "try:\n"
        "    time.sleep(30)\n"
        "except KeyboardInterrupt:\n"
        "    print('하위 정리 끝', flush=True)\n"
        "    print('@@RESULT {\"ok\": false, \"code\": \"INTERRUPTED\", \"reason\": \"중단\"}', flush=True)\n"
        "    raise SystemExit(130)\n")
    # 하위 스크립트는 새 세션: 이 시험에서 pytest 에 보내는 SIGINT 를 같이 받지 않게 (실행기가 run_kitting 에만 보내는 경우와 같다)
    real_popen = R.subprocess.Popen
    R_popen = lambda *a, **k: real_popen(*a, start_new_session=True, **k)  # noqa: E731
    timer = threading.Timer(1.0, lambda: os.kill(os.getpid(), signal.SIGINT))
    try:
        R.subprocess.Popen = R_popen
        timer.start()
        with pytest.raises(KeyboardInterrupt):
            R.stream([sys.executable, str(child)], "집기", tmp_path)
    finally:
        R.subprocess.Popen = real_popen
        timer.cancel()
    out = capsys.readouterr().out
    assert "하위 단계에도 멈춤 신호를 보냅니다" in out
    assert "    하위 정리 끝" in out
