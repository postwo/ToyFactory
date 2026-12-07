"""대시보드 시작 버튼 → 공정 실행기 시험 (ROS·로봇 없이, 가짜 프로세스)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "kitting"))

import process_launcher as KL  # noqa: E402


class FakeChild:
    def __init__(self):
        self.code = None
        self.result = None
        self.interrupted = 0

    def poll(self):
        return self.code

    def interrupt(self):
        self.interrupted += 1


def make(confirm=True, extra=()):
    started, said = [], []
    sent = []

    def spawn(args):
        child = FakeChild()
        started.append((args, child))
        return child
    launcher = KL.ProcessLauncher(spawn, list(extra), confirm, said.append, sent.append)
    launcher.sent = sent
    return launcher, started, said


def test_start_runs_cycle1_with_motion():
    launcher, started, _ = make()
    launcher.command("START")

    args = started[0][0]
    assert args[1].endswith("run_kitting.py")
    assert args[2:] == ["--card", "--no-wait", "--confirm-motion"]


def test_plan_only_never_moves():
    launcher, started, _ = make(confirm=False)
    launcher.command("START")

    assert "--confirm-motion" not in started[0][0]


def test_start_while_running_is_ignored_then_accepted_after_exit():
    launcher, started, said = make()
    launcher.command("START")
    launcher.command("START")
    assert len(started) == 1
    assert "무시" in said[-1]

    started[0][1].code = 1          # 키팅이 멈춤으로 끝남
    launcher.command("START")
    assert len(started) == 2


def test_other_commands_are_left_to_run_kitting():
    launcher, started, _ = make()
    for text in ("PAUSE", "RESUME", "ACK_MATCH", ""):
        launcher.command(text)
    assert started == []


def test_extra_options_are_passed_before_motion_flag():
    launcher, started, _ = make(extra=["--immediate-pause"])
    launcher.command(" START\n")

    assert started[0][0][-2:] == ["--immediate-pause", "--confirm-motion"]


def test_launcher_owns_cycle_and_motion_flags():
    import pytest
    for bad in ("--confirm-motion", "--cycle2", "--wait-start"):
        with pytest.raises(SystemExit):
            KL.main(["--", bad])


def test_failed_run_tells_dashboard_why():
    launcher, started, _ = make()
    launcher.command("START")
    child = started[0][1]
    child.result = {"ok": False, "code": "CARD_NOT_READ",
                    "reason": "카드를 확정하지 못했습니다: 22프레임 안에 카드를 확정 못 함 (확정 {}, 필요 3)"}
    child.code = 1
    assert not launcher.busy

    assert launcher.sent == [{"code": "RUN_STOPPED", "stop_code": "CARD_NOT_READ",
                              "reason": "카드를 확정하지 못했습니다: 22프레임 안에 카드를 확정 못 함 (확정 {}, 필요 3)"}]


def test_normal_end_sends_nothing():
    launcher, started, _ = make()
    launcher.command("START")
    started[0][1].code = 0
    assert not launcher.busy
    assert launcher.sent == []


def test_stop_event_without_result_or_on_ctrl_c():
    assert KL.stop_event(1, None)["stop_code"] == "RUN_FAILED"
    assert KL.stop_event(130, None) == {"code": "RUN_STOPPED", "reason": "사람이 Ctrl+C 로 중단", "stop_code": "INTERRUPTED"}
    assert KL.stop_event(1, {"ok": False, "code": "ARM_NOT_AT_START", "reason": "팔이 시작 자세가 아님."}) == {
        "code": "RUN_STOPPED", "reason": "팔이 시작 자세가 아님", "stop_code": "ARM_NOT_AT_START"}


def test_logged_child_reads_only_run_kittings_own_result_line(tmp_path):
    """run_kitting 은 하위 스크립트 출력을 들여 써서 보여 준다 → 하위의 결과 줄을 run_kitting 결과로 읽지 않는다."""
    script = tmp_path / "fake_run.py"
    script.write_text(
        "print('    @@RESULT {\"ok\": false, \"code\": \"VISION_NOT_FOUND\", \"reason\": \"하위\"}')\n"
        "print('[멈춤] 사람이 읽는 줄')\n"
        "print('@@RESULT {\"ok\": false, \"code\": \"HOVER_OFF\", \"reason\": \"22 mm 어긋남\"}')\n"
        "raise SystemExit(1)\n")
    child = KL.spawn_logged(tmp_path / "logs")([sys.executable, str(script)])
    child.process.wait()
    child.done.wait(5)
    assert child.poll() == 1
    assert KL.stop_event(1, child.result) == {"code": "RUN_STOPPED", "reason": "22 mm 어긋남", "stop_code": "HOVER_OFF"}


# ---------------------------------------------------------------- 실행기를 끌 때
def test_shutdown_interrupts_running_kitting_and_reports_it():
    launcher, started, said = make()
    launcher.command("START")
    child = started[0][1]

    def sleep(_s):
        child.code = 130            # 멈춤 신호를 받은 키팅이 정리를 마치고 끝남
    launcher.shutdown(wait_s=5, sleep=sleep)
    assert child.interrupted == 1
    assert launcher.sent == [{"code": "RUN_STOPPED", "reason": "사람이 Ctrl+C 로 중단", "stop_code": "INTERRUPTED"}]
    assert not launcher.busy


def test_shutdown_gives_up_waiting_but_still_tells_dashboard():
    launcher, started, said = make()
    launcher.command("START")
    t = iter(range(100))
    launcher.shutdown(wait_s=3, sleep=lambda s: None, clock=lambda: next(t))
    assert started[0][1].interrupted == 1
    assert launcher.sent[-1]["stop_code"] == "INTERRUPTED"
    assert "아직 끝나지 않았습니다" in said[-1]


def test_shutdown_when_idle_does_nothing():
    launcher, started, _ = make()
    launcher.shutdown(wait_s=1, sleep=lambda s: None)
    assert started == [] and launcher.sent == []


def test_tail_waits_for_whole_lines(tmp_path):
    path = tmp_path / "log"
    path.write_text("")
    got, writes = [], iter(["첫 줄\n두 ", "번째 줄\n", "끝 (줄바꿈 없음)"])
    done = {"v": False}

    def sleep(_s):
        try:
            with path.open("a", encoding="utf-8") as f:
                f.write(next(writes))
        except StopIteration:
            done["v"] = True
    KL.tail(path, lambda: done["v"], got.append, sleep=sleep)
    assert got == ["첫 줄\n", "두 번째 줄\n", "끝 (줄바꿈 없음)\n"]


# ---------------------------------------------------------------- 실제 프로세스 (로봇 없음)
FAKE_RUN = """
import sys, time
print("시작", flush=True)
try:
    while True:
        print("도는 중", flush=True)
        time.sleep(0.05)
except KeyboardInterrupt:
    time.sleep(0.3)                     # 정리 (실행 로그 aborted, 서버 끄기 흉내)
    print("정리 끝", flush=True)
    open(sys.argv[1], "w").write("cleaned")
    print('@@RESULT {"ok": false, "code": "INTERRUPTED", "reason": "사람이 Ctrl+C 로 중단"}', flush=True)
    sys.exit(130)
"""


def test_interrupt_lets_kitting_clean_up_and_keeps_log(tmp_path):
    import time
    script = tmp_path / "fake_run.py"
    script.write_text(FAKE_RUN)
    marker = tmp_path / "cleaned"
    child = KL.spawn_logged(tmp_path / "logs")([sys.executable, str(script), str(marker)])
    time.sleep(0.5)
    child.interrupt()
    child.process.wait(10)
    child.done.wait(5)
    assert child.poll() == 130
    assert marker.read_text() == "cleaned"
    assert child.result["code"] == "INTERRUPTED"
    log = next((tmp_path / "logs").glob("*.log")).read_text()
    assert "정리 끝" in log and "BrokenPipe" not in log


def test_kitting_cleans_up_when_launcher_is_killed(tmp_path):
    """실행기가 kill -9 로 죽어도 키팅은 SIGINT 를 받아 정리 길로 끝난다 (파이프가 없으니 BrokenPipeError 도 없다)."""
    import os
    import signal
    import subprocess
    import time
    script = tmp_path / "fake_run.py"
    script.write_text(FAKE_RUN)
    marker = tmp_path / "cleaned"
    launcher_py = tmp_path / "fake_launcher.py"
    launcher_py.write_text(
        "import sys, time\n"
        f"sys.path.insert(0, {str(Path(__file__).resolve().parents[1] / 'kitting')!r})\n"
        "import process_launcher as KL\n"
        f"c = KL.spawn_logged(__import__('pathlib').Path({str(tmp_path / 'logs')!r}))"
        f"([sys.executable, {str(script)!r}, {str(marker)!r}])\n"
        "print(c.process.pid, flush=True)\n"
        "time.sleep(60)\n")
    fake = subprocess.Popen([sys.executable, str(launcher_py)], stdout=subprocess.PIPE, text=True)
    kid = None
    for line in fake.stdout:
        if line.strip().isdigit():
            kid = int(line.strip())
            break
    time.sleep(0.5)
    fake.send_signal(signal.SIGKILL)
    fake.wait(5)
    end = time.monotonic() + 10
    while time.monotonic() < end and not marker.exists():
        time.sleep(0.1)
    assert marker.read_text() == "cleaned"
    end = time.monotonic() + 5
    while time.monotonic() < end:
        try:
            os.kill(kid, 0)
            time.sleep(0.1)
        except ProcessLookupError:
            break
    else:
        raise AssertionError("키팅 프로세스가 끝나지 않았습니다")
