"""키팅의 작업자 명령 처리 시험 (ROS 없이, 가짜 명령)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "kitting"))

from operator_gate import OperatorGate  # noqa: E402


def gate(*batches):
    """부를 때마다 batches 를 하나씩 돌려주고, 다 쓰면 빈 목록. 시계는 부를 때마다 1초."""
    queue, sent, ticks = list(batches), [], iter(range(10_000))
    made = OperatorGate(lambda _t: queue.pop(0) if queue else [], sent.append, clock=lambda: next(ticks))
    return made, sent, queue


def test_without_commands_it_continues():
    made, sent, _ = gate([])

    assert made.checkpoint() is False and sent == []


def test_pause_waits_for_resume():
    made, sent, queue = gate(["PAUSE"], [], ["START"], ["RESUME"])

    assert made.checkpoint() is True
    assert sent == ["OPERATOR_PAUSE", "OPERATOR_RESUME"] and queue == []


def test_pause_cancelled_before_the_boundary_does_not_stop():
    made, sent, _ = gate(["PAUSE", "RESUME"])

    assert made.checkpoint() is False and sent == []


def test_start_ignores_old_commands():
    made, _, _ = gate(["START"], [], ["START"])

    assert made.wait_start(100) is True


def test_old_start_alone_does_not_start():
    made, _, _ = gate(["START"])

    assert made.wait_start(5) is False


def test_without_a_channel_it_never_blocks():
    made = OperatorGate(None, lambda _c: None)

    assert made.available is False and made.checkpoint() is False
