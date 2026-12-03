"""arm.py (FR5 도구 호출 창구) 와 run_kitting 의 멈춤 정리. 로봇·ROS 없이 가짜 도구 출력으로 본다."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "kitting"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import arm  # noqa: E402
import fr5_client  # noqa: E402
import kitting_launcher as KL  # noqa: E402
import run_result as RR  # noqa: E402


def fake_tool(monkeypatch, outputs):
    """fr5_client.run 이 outputs 를 차례로 돌려준다 (returncode, stdout). 부른 인자 목록을 돌려준다."""
    seq, calls = iter(outputs), []

    def run(args, env=None, timeout=None):
        calls.append(args)
        code, out = next(seq)
        return fr5_client.Result(code, out)
    monkeypatch.setattr(arm.fr5_client, "run", run)
    monkeypatch.setattr(arm.time, "sleep", lambda s: None)
    monkeypatch.setattr(arm.runlog, "event", lambda *a, **k: None)
    return calls


def test_one_stop_class_for_all_kitting_modules():
    import pick_item as P
    import run_kitting as R
    # hover_check·orient_check 는 P.Stop 을 던진다 → run_kitting 의 except 에서 원인 코드 그대로 잡혀야 한다
    assert P.Stop is R.Stop is arm.Stop
    assert isinstance(P.Stop("x", "HOVER_OFF"), R.Stop)


def test_run_tool_retries_only_connect_failures_before_motion(monkeypatch):
    calls = fake_tool(monkeypatch, [(1, "[오류] 로봇 연결 실패 (RPC=-2)"), (1, "[오류] 로봇 연결 실패"), (0, "도착")])
    out = arm.run_tool(["pose_tool", "goto", "scan_kitbox_r"], "이동", "move")
    assert out == "도착" and len(calls) == 3
    assert calls[0][-1] == "--confirm-motion"


def test_run_tool_does_not_retry_after_motion_started(monkeypatch):
    calls = fake_tool(monkeypatch, [(1, "[이동] MoveL 시작\n[오류] 로봇 연결 실패")])
    with pytest.raises(arm.Stop) as e:
        arm.run_tool(["nudge_tool", "to"], "이동", "move")
    assert len(calls) == 1 and e.value.code == "TOOL_FAILED"


def test_run_tool_gives_up_after_connect_tries(monkeypatch):
    calls = fake_tool(monkeypatch, [(1, "로봇 연결 실패")] * arm.CONNECT_TRIES)
    with pytest.raises(arm.Stop):
        arm.run_tool(["gripper_tool", "move", "100"], "그리퍼", "release")
    assert len(calls) == arm.CONNECT_TRIES


@pytest.mark.parametrize("out, code", [
    ("목표 위치에 역운동학 해가 없습니다. 움직이지 않았습니다.", "UNREACHABLE"),
    ("[이동] MoveL\n[실패] 반환 코드 186", "MOTION_STOPPED"),
    ("역운동학 해: 있음\n[실패] 반환 코드 14", "TOOL_FAILED"),
])
def test_run_tool_failure_codes(monkeypatch, out, code):
    fake_tool(monkeypatch, [(1, out)])
    with pytest.raises(arm.Stop) as e:
        arm.run_tool(["nudge_tool", "to"], "이동", "place", slot=2)
    assert e.value.code == code


def test_plan_only_run_tool_has_no_confirm_flag(monkeypatch):
    calls = fake_tool(monkeypatch, [(0, "역운동학 해: 있음")])
    arm.run_tool(["nudge_tool", "to"], "계획", confirm=False)
    assert "--confirm-motion" not in calls[0]


def test_read_tcp_and_joints(monkeypatch):
    show = ("관절 [deg]: -46.66 -152.72 -28.35 -87.04 90.71 39.77\n"
            "TCP 자세 [deg]: rx -179.0, ry 1.75, rz -176.4\n"
            "TCP 위치 [mm]: x 535.2, y -713.1, z 80.5\n")
    fake_tool(monkeypatch, [(1, ""), (0, show), (0, show)])     # 첫 번째는 연결이 끊겨 빈 출력
    assert arm.read_tcp() == ([535.2, -713.1, 80.5], [-179.0, 1.75, -176.4])
    assert arm.read_joints()[0] == -46.66


def test_read_tcp_stops_with_rpc_read_fail(monkeypatch):
    fake_tool(monkeypatch, [(1, "")] * 3)
    with pytest.raises(arm.Stop) as e:
        arm.read_tcp()
    assert e.value.code == "RPC_READ_FAIL"


def test_reachable_pose(monkeypatch):
    fake_tool(monkeypatch, [(1, ""), (0, "역운동학 해: 없음")])
    assert arm.reachable_pose(500, -700, 150, -179.9, 0, -178.7) is False


# ---------------------------------------------------------------- run_kitting 멈춤 정리
def start_run(monkeypatch, tmp_path, fail):
    """움직이는 실행을 시작한 뒤 run_cycle 에서 fail 이 나게 한다. (종료 코드, 출력에 쓴 fr5_run 명령들)."""
    import run_kitting as R
    runs = []
    monkeypatch.setattr(sys, "argv", ["run_kitting.py", "--confirm-motion", "--no-server"])
    monkeypatch.setattr(R.P.F, "results_dir", lambda: tmp_path)
    monkeypatch.setattr(R, "start_position", lambda: (True, False, None))
    monkeypatch.setattr(R, "gripper_info", lambda: (True, 100))
    monkeypatch.setattr(R.SE, "start", lambda *a, **k: None)
    monkeypatch.setattr(R.runlog, "event", lambda *a, **k: None)
    monkeypatch.setattr(R, "fr5_run", lambda *a: runs.append(a))
    monkeypatch.setattr(R, "start_estop_watch", lambda motion: None)   # 대시보드 비상정지 수신은 test_estop 에서 본다

    def boom(*a, **k):
        raise fail
    monkeypatch.setattr(R, "run_cycle", boom)
    with pytest.raises(SystemExit) as e:
        R.main()
    return e.value.code, runs


@pytest.mark.parametrize("fail, code", [
    (SystemExit("카메라 영상이 안 옵니다. realsense2_camera 노드와 ROS_DOMAIN_ID 를 확인하세요."), "UNEXPECTED_EXIT"),
    (arm.Stop("hover 화면에서 22 mm 어긋나 있습니다", "HOVER_OFF"), "HOVER_OFF"),
    (RuntimeError("뜻밖의 오류"), "UNEXPECTED_ERROR"),
])
def test_any_failure_after_start_closes_the_run_log_and_prints_stop_line(monkeypatch, tmp_path, capsys, fail, code):
    exit_code, runs = start_run(monkeypatch, tmp_path, fail)
    assert exit_code == 1
    assert runs[0][0] == "start"
    assert runs[-1][:4] == ("end", "fail", "--cause", code)       # 실행 로그가 열린 채 남지 않는다
    out = capsys.readouterr().out
    assert any(ln.startswith("[멈춤]") for ln in out.splitlines())  # 사람이 읽는 줄
    assert KL.stop_event(1, RR.parse(out))["stop_code"] == code      # 실행기는 결과 줄로 원인을 대시보드에 넘긴다


def test_run_log_start_failure_stops_with_hint(monkeypatch, capsys):
    import run_kitting as R

    class Done:
        returncode = 1
    monkeypatch.setattr(R.subprocess, "run", lambda *a, **k: Done)
    with pytest.raises(arm.Stop) as e:
        R.fr5_run("start", "kitting")
    assert e.value.code == "RUN_LOG_FAILED" and "fr5_run end fail" in str(e.value)
    R.fr5_run_safe("end", "fail")                                  # 정리 중에는 예외를 내지 않는다


def test_server_down_and_busy_are_named_and_not_retried(monkeypatch):
    """서버를 못 켬(CONNECT_FAIL)·다른 도구가 접속을 빌려 감(FR5_BUSY)은 이름을 붙여 멈추고, 연결 재시도를 하지 않는다."""
    for out, code in (("[오류] FR5 서버를 켜지 못해 실행하지 않습니다 (FR5_SERVER_DOWN): x", "CONNECT_FAIL"),
                      ("[오류] FR5 접속을 skewer_tool (pid 9) 가 쓰는 중이라 nudge_tool 를 실행하지 않습니다 (FR5_BUSY).", "FR5_BUSY")):
        calls = fake_tool(monkeypatch, [(1, out), (0, "도착")])
        with pytest.raises(arm.Stop) as e:
            arm.run_tool(["nudge_tool", "to"], "이동", "move")
        assert e.value.code == code and len(calls) == 1
