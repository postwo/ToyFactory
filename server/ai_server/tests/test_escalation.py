"""넘김 조건: 멈춘 증상과 1순위 원인 단계가 맞지 않으면 Claude Code 로 넘긴다 (FR5)."""
from app.escalation import STOP_CAUSE_MISMATCH, escalation_reasons, stop_cause_mismatch


def _analysis(cause: str, conf: float = 0.85) -> dict:
    return {"overall_assessment": "x", "recommended_checks": [],
            "findings": [{"anomaly": "a", "evidence_sufficient": True,
                          "likely_causes": [{"cause_code": cause, "explanation": "e", "confidence": conf}]}]}


def _fr5(stopped_by):
    return {"robot": "fr5", "outcome": {"status": "fail", "stopped_by": stopped_by}}


def test_vision_stop_with_card_cause_escalates():
    # 2026-11-29: 스타푸르트를 못 찾아 멈췄는데 CARD_TOO_SMALL 같은 다른 단계 코드
    assert stop_cause_mismatch(_fr5("VISION_NOT_FOUND"), "CARD_TOO_SMALL")
    reasons = escalation_reasons(_analysis("CARD_TOO_SMALL"), None, [], confidence_below=0.6, repeat_n=2,
                                 summary=_fr5("VISION_NOT_FOUND"))
    assert STOP_CAUSE_MISMATCH in reasons


def test_same_stage_cause_does_not_escalate():
    for cause in ("COLOR_CONFUSION", "VISION_LOW_CONFIDENCE", "TRAY_CAMERA_OFFSET"):
        assert not stop_cause_mismatch(_fr5("VISION_NOT_FOUND"), cause)
    assert escalation_reasons(_analysis("COLOR_CONFUSION"), None, [], confidence_below=0.6, repeat_n=2,
                              summary=_fr5("VISION_NOT_FOUND")) == []


def test_unknown_stop_or_limo_summary_is_ignored():
    assert not stop_cause_mismatch(_fr5("TOOL_FAILED"), "CARD_TOO_SMALL")   # 원인을 말하지 않는 증상
    assert not stop_cause_mismatch({"robot": "limo", "outcome": {"stopped_by": "VISION_X"}}, "CARD_Y")
    assert not stop_cause_mismatch(None, "CARD_Y")


def test_estop_without_human_reason_needs_review_but_does_not_escalate():
    from app.escalation import review_reason
    s = {"robot": "fr5", "outcome": {"status": "fail", "stopped_by": "TOOL_FAILED",
                                     "motion_stopped_midway": {"step": "grasp", "estop_reason_by_human": None}}}
    reasons = escalation_reasons(_analysis("TRAY_CAMERA_OFFSET", 0.95), None, [], confidence_below=0.6, repeat_n=2, summary=s)
    assert reasons == []                                   # Claude 는 사람이 요청할 때만
    assert review_reason(s, reasons, "ollama")             # 대신 확인 필요
    s["outcome"]["motion_stopped_midway"]["estop_reason_by_human"] = "민무늬 면을 잡으려 해서"
    assert review_reason(s, [], "ollama") is None
