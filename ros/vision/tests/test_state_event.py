"""키팅 진행 알림 시험 (ROS 없이, 가짜 발행기)."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "kitting"))

import run_packing as RP  # noqa: E402
import state_event as SE  # noqa: E402


def opened():
    sent, closed = [], []
    SE.start(lambda: (sent.append, lambda: closed.append(True)))
    return sent, closed


def test_does_nothing_before_start():
    SE.stop()
    SE.emit("OPERATOR_START")


def test_events_carry_round_and_skip_empty_values():
    sent, _ = opened()
    SE.emit("OPERATOR_START")
    SE.set_round(2)
    SE.emit("ITEM_PACKED", fruit="kiwi", retry=None)

    assert [json.loads(s) for s in sent] == [
        {"code": "OPERATOR_START", "round": 1}, {"code": "ITEM_PACKED", "round": 2, "fruit": "kiwi"},
    ]
    SE.stop()


def test_stop_closes_once_and_silences():
    sent, closed = opened()
    SE.stop()
    SE.stop()
    SE.emit("KITTING_DONE")

    assert closed == [True] and sent == []


def test_failures_never_raise():
    def broken_open():
        raise RuntimeError("no ros")

    SE.start(broken_open)
    SE.emit("OPERATOR_START")

    def broken_publish(_):
        raise RuntimeError("publish failed")

    def broken_close():
        raise RuntimeError("close failed")

    SE.start(lambda: (broken_publish, broken_close))
    SE.emit("OPERATOR_START")
    SE.stop()


def test_command_sends_one_event_with_measurements():
    sent = []

    assert SE.main(["PACK_OK", "--gap-mm", "3.2", "--tilt-deg", "1.1"], lambda: (sent.append, lambda: None)) == 0
    assert [json.loads(s) for s in sent] == [{"code": "PACK_OK", "round": 1, "gap_mm": 3.2, "tilt_deg": 1.1}]


def test_command_reports_when_ros_is_missing():
    def broken():
        raise RuntimeError("no ros")

    assert SE.main(["LOADED"], broken) == 1


def run_packing(args, output, code):
    sent = []
    result = RP.run(args, runner=lambda command: (output, lambda: code),
                    opener=lambda: (sent.append, lambda: None))
    return result, [json.loads(s)["code"] for s in sent]


def test_packing_reports_start_and_a_slip_stop():
    result = run_packing(["--vel=5", "--confirm-motion"], ["1단계 LID_HELD\n", "[정지] 뚜껑이 밀림 (SLIP)\n"], 1)

    assert result == (1, ["PACKING", "PACK_CHECK_FAIL"])


def test_seating_is_not_reported_as_passed():
    assert run_packing(["--confirm-motion"], ["안착 높이에 닿았습니다.\n"], 0) == (0, ["PACKING"])


def test_plan_only_and_setup_errors_do_not_claim_a_failed_check():
    assert run_packing([], ["계획만 출력했습니다.\n"], 0) == (0, [])
    assert run_packing(["--confirm-motion"], ["[오류] 카메라 영상이 끊겼습니다.\n"], 1) == (1, ["PACKING"])

