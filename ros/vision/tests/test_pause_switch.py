"""즉시 일시정지 스위치 시험 (ROS·로봇 없이, 파일만)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "kitting"))

from pause_switch import PauseSwitch  # noqa: E402


def make(tmp_path):
    sent = []
    switch = PauseSwitch(tmp_path / "pause", lambda _t: [], sent.append)
    switch.prepare()
    return switch, sent


def request(switch):
    return switch.path.read_text().strip()


def test_pause_while_idle_is_announced_at_once(tmp_path):
    switch, sent = make(tmp_path)
    switch.state_path.write_text("idle\n")

    switch.step(["PAUSE"])

    assert request(switch) == "pause" and sent == ["OPERATOR_PAUSE"]


def test_pause_is_not_announced_when_the_tools_never_report(tmp_path):
    switch, sent = make(tmp_path)

    switch.step(["PAUSE"])
    switch.step([])

    assert request(switch) == "pause" and sent == []


def test_pause_while_moving_waits_until_the_arm_stands(tmp_path):
    switch, sent = make(tmp_path)
    switch.state_path.write_text("moving\n")

    switch.step(["PAUSE"])
    assert request(switch) == "pause" and sent == []

    switch.state_path.write_text("paused\n")
    switch.step([])
    switch.step([])
    assert sent == ["OPERATOR_PAUSE"]


def test_resume_continues(tmp_path):
    switch, sent = make(tmp_path)
    switch.state_path.write_text("idle\n")

    switch.step(["PAUSE"])
    switch.step(["RESUME"])

    assert request(switch) == "run" and sent == ["OPERATOR_PAUSE", "OPERATOR_RESUME"]
    assert switch.checkpoint() is False


def test_resume_without_pause_and_other_commands_do_nothing(tmp_path):
    switch, sent = make(tmp_path)

    switch.step(["RESUME", "START", "ACK_MATCH"])

    assert request(switch) == "run" and sent == []


def test_close_never_resumes(tmp_path):
    switch, _ = make(tmp_path)
    switch.step(["PAUSE"])

    switch.close()

    assert request(switch) == "stop"


def test_thread_reads_commands(tmp_path):
    queue = [["PAUSE"]]
    sent = []
    switch = PauseSwitch(tmp_path / "pause", lambda _t: queue.pop() if queue else [], sent.append)
    switch.start()
    switch.state_path.write_text("idle\n")
    for _ in range(200):
        if sent:
            break
        __import__("time").sleep(0.01)
    switch.close()

    assert sent == ["OPERATOR_PAUSE"] and request(switch) == "stop"
