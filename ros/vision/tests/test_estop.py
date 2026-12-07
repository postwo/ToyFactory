"""대시보드 비상정지 → 요청 파일 stop → 키팅 멈춤 (로봇 없이. 마지막 시험만 실제 ROS 토픽을 쓴다)."""
import os
import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "kitting"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import estop as ES  # noqa: E402
import process_launcher as KL  # noqa: E402
import run_result as RR  # noqa: E402
from pause_switch import PauseSwitch  # noqa: E402


# ---------------------------------------------------------------- 요청 파일
def test_motion_file_stop_is_sticky(tmp_path):
    f = ES.MotionFile(tmp_path / "pause")
    f.prepare()
    assert f.path.read_text().strip() == "run"
    assert f.set("pause") and f.path.read_text().strip() == "pause"
    f.stop()
    assert not f.set("run")                                   # 비상정지 뒤에는 run 으로 되돌리지 않는다
    f.prepare()                                               # 즉시 일시정지를 켜며 다시 불러도
    assert f.path.read_text().strip() == "stop"


def test_resume_cannot_undo_estop(tmp_path):
    f = ES.MotionFile(tmp_path / "pause")
    sent = []
    switch = PauseSwitch(f, lambda _t: [], sent.append)
    switch.prepare()
    switch.step(["PAUSE"])
    f.stop()                                                  # 정지 중에 대시보드 비상정지
    switch.step(["RESUME"])
    assert f.path.read_text().strip() == "stop"
    assert "OPERATOR_RESUME" not in sent


# ---------------------------------------------------------------- 수신
def fake_opener(holder):
    def opener(on_value):
        holder["on_value"] = on_value
        return (lambda t: time.sleep(0.01)), (lambda: holder.__setitem__("closed", True)), (lambda: 1)
    return opener


def test_watch_fires_once_on_true():
    holder, fired = {}, []
    w = ES.EstopWatch(lambda: fired.append(1), opener=fake_opener(holder))
    assert w.start()
    holder["on_value"](False)
    assert w.seen.is_set() and fired == []
    holder["on_value"](True)
    holder["on_value"](True)
    assert fired == [1]
    w.close()
    assert holder["closed"]


def test_watch_start_failure_is_reported_not_raised():
    def broken(_on_value):
        raise RuntimeError("rclpy 없음")
    w = ES.EstopWatch(lambda: None, opener=broken)
    assert not w.start() and "rclpy 없음" in w.error


def test_on_estop_writes_stop_and_interrupts_main(tmp_path, monkeypatch):
    import run_kitting as R
    holder = {}
    monkeypatch.setattr(R, "ESTOP_HIT", threading.Event())
    monkeypatch.setattr(R.ES, "EstopWatch", lambda cb: type("W", (), {
        "start": lambda self: holder.setdefault("cb", cb) is not None, "wait_first": lambda self, t: True})())
    f = ES.MotionFile(tmp_path / "pause")
    f.prepare()
    R.start_estop_watch(f)
    with pytest.raises(KeyboardInterrupt):
        holder["cb"]()                                        # 받는 스레드에서 부르는 것과 같다
        for _ in range(100):                                  # 주 스레드는 다음 바이트코드에서 끊긴다
            time.sleep(0.01)
    assert f.path.read_text().strip() == "stop" and R.ESTOP_HIT.is_set()


# ---------------------------------------------------------------- run_kitting 전체 흐름
def run_main(monkeypatch, tmp_path, during_cycle):
    """움직이는 실행을 시작하고 run_cycle 안에서 during_cycle() 을 부른다. (종료 코드, fr5_run 명령들, 출력의 결과)."""
    import run_kitting as R
    runs, seen_env = [], {}
    monkeypatch.setattr(R, "ESTOP_HIT", threading.Event())
    monkeypatch.setattr(sys, "argv", ["run_kitting.py", "--confirm-motion", "--no-server"])
    monkeypatch.setattr(R.P.F, "results_dir", lambda: tmp_path)
    monkeypatch.setattr(R, "start_position", lambda: (True, False, None))
    monkeypatch.setattr(R, "gripper_info", lambda: (True, 100))
    monkeypatch.setattr(R.SE, "start", lambda *a, **k: None)
    monkeypatch.setattr(R.runlog, "event", lambda *a, **k: None)
    monkeypatch.setattr(R, "fr5_run", lambda *a: runs.append(a))
    monkeypatch.setattr(R, "start_estop_watch", lambda motion: seen_env.setdefault("motion", motion) and None)

    def cycle(*a, **k):
        path = os.environ["FR5_PAUSE_FILE"]
        seen_env["file"] = Path(path).read_text().strip()
        during_cycle(R, seen_env["motion"])
    monkeypatch.setattr(R, "run_cycle", cycle)
    with pytest.raises(SystemExit) as e:
        R.main()
    return e.value.code, runs, seen_env


def estop_now(R, motion):
    motion.stop()
    R.ESTOP_HIT.set()
    raise KeyboardInterrupt                                   # interrupt_main 이 주 스레드에서 내는 것


def tool_failed_after_estop(R, motion):
    motion.stop()
    R.ESTOP_HIT.set()
    raise R.Stop("재료 위 hover 로 이동 실패 (종료 코드 1)", "TOOL_FAILED")   # 멈춘 도구가 먼저 실패로 돌아온 경우


@pytest.mark.parametrize("during", [estop_now, tool_failed_after_estop])
def test_dashboard_estop_ends_run_with_estop_code(monkeypatch, tmp_path, capsys, during):
    code, runs, seen = run_main(monkeypatch, tmp_path, during)
    assert code == 1
    assert seen["file"] == "run"                              # 실행 중에는 run, 도구가 FR5_PAUSE_FILE 로 읽는다
    assert runs[-1][:4] == ("end", "fail", "--cause", "ESTOP_DASHBOARD")
    out = capsys.readouterr().out
    assert KL.stop_event(1, RR.parse(out))["stop_code"] == "ESTOP_DASHBOARD"
    assert "FR5_PAUSE_FILE" not in os.environ


def test_plain_ctrl_c_is_still_interrupted(monkeypatch, tmp_path, capsys):
    def ctrl_c(R, motion):
        raise KeyboardInterrupt
    code, runs, _ = run_main(monkeypatch, tmp_path, ctrl_c)
    assert code == 130 and runs[-1][:2] == ("end", "aborted")


# ---------------------------------------------------------------- 실행기
def test_launcher_refuses_start_while_estop():
    started, sent = [], []
    launcher = KL.ProcessLauncher(lambda args: started.append(args), [], True, lambda s: None, sent.append)
    launcher.set_estop(True)
    launcher.command("START")
    assert started == [] and sent[-1]["stop_code"] == "ESTOP_ACTIVE"
    launcher.set_estop(False)
    launcher.command("START")
    assert len(started) == 1


# ---------------------------------------------------------------- 실제 ROS (래치 토픽)
def test_watch_receives_latched_estop_over_ros(monkeypatch):
    rclpy = pytest.importorskip("rclpy")
    from rclpy.context import Context
    from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
    from std_msgs.msg import Bool
    domain = 142                                              # 다른 시스템과 겹치지 않는 시험용 도메인
    monkeypatch.setenv("GLR_STATE_DOMAIN", str(domain))
    ctx = Context()
    rclpy.init(context=ctx, domain_id=domain)
    node = rclpy.create_node("fake_main_server", context=ctx)
    qos = QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.TRANSIENT_LOCAL)
    pub = node.create_publisher(Bool, ES.TOPIC, qos)
    pub.publish(Bool(data=True))                              # 키팅이 켜지기 전에 이미 눌려 있음 (래치)
    fired = threading.Event()
    w = ES.EstopWatch(fired.set)
    try:
        assert w.start()
        assert fired.wait(10.0)
    finally:
        w.close()
        node.destroy_node()
        ctx.try_shutdown()
