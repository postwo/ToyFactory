"""대시보드 시작 버튼 → 키팅 실행기 시험 (ROS·로봇 없이, 가짜 프로세스)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "kitting"))

import kitting_launcher as KL  # noqa: E402


class FakeChild:
    def __init__(self):
        self.code = None
        self.stop_line = None

    def poll(self):
        return self.code


def make(confirm=True, extra=()):
    started, said = [], []
    sent = []

    def spawn(args):
        child = FakeChild()
        started.append((args, child))
        return child
    launcher = KL.KittingLauncher(spawn, list(extra), confirm, said.append, sent.append)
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
    child.stop_line = "[멈춤] 카드를 확정하지 못했습니다: 22프레임 안에 카드를 확정 못 함 (확정 {}, 필요 3)  (원인 코드 CARD_NOT_READ). 팔은 지금 자리에 있습니다."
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


def test_stop_event_without_stop_line_or_on_ctrl_c():
    assert KL.stop_event(1, None)["stop_code"] == "RUN_FAILED"
    assert KL.stop_event(130, None) == {"code": "RUN_STOPPED", "reason": "사람이 Ctrl+C 로 중단", "stop_code": "INTERRUPTED"}
    assert KL.stop_event(1, "[멈춤] 팔이 시작 자세가 아님 (원인 코드 ARM_NOT_AT_START). 팔은 지금 자리에 있습니다.") == {
        "code": "RUN_STOPPED", "reason": "팔이 시작 자세가 아님", "stop_code": "ARM_NOT_AT_START"}
