"""덮개 집기·이동 보고 시험 (ROS 없이, 가짜 발행기)."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "kitting"))

import lid_report as LR  # noqa: E402


def fake():
    sent, closed = [], []
    return sent, closed, lambda domain: (sent.append, lambda: closed.append(True))


@pytest.mark.parametrize("state, phase", [
    ("MOVING_TO_LID", "PICK"), ("LID_GRIPPED", "PICK"), ("MOVING_TO_BOX", "CARRY"),
])
def test_build_has_phase_and_state(state, phase):
    assert json.loads(LR.build(state)) == {"phase": phase, "state": state}


def test_unknown_state_is_rejected():
    with pytest.raises(ValueError):
        LR.build("FLYING")


def test_main_sends_once_and_closes():
    sent, closed, opener = fake()

    assert LR.main(["LID_GRIPPED"], opener=opener) == 0
    assert [json.loads(s)["state"] for s in sent] == ["LID_GRIPPED"]
    assert closed == [True]


def test_main_passes_domain():
    asked = []

    def opener(domain):
        asked.append(domain)
        return (lambda data: None), (lambda: None)

    LR.main(["LID_GRIPPED", "--domain", "55"], opener=opener)

    assert asked == [55]


def test_main_reports_failure_without_ros():
    def broken(domain):
        raise RuntimeError("no ros")

    assert LR.main(["LID_GRIPPED"], opener=broken) == 1


def test_closes_even_when_sending_fails():
    closed = []

    def failing_send(data):
        raise RuntimeError("send failed")

    code = LR.main(["LID_GRIPPED"], opener=lambda domain: (failing_send, lambda: closed.append(True)))

    assert code == 1 and closed == [True]