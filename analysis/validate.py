"""LLM 응답이 정해진 JSON 스키마를 지키는지 확인한다. 안 지키면 UNKNOWN으로 처리한다."""
from __future__ import annotations

import json

REQUIRED_KEYS = {"overall_assessment", "findings", "recommended_checks"}

FALLBACK = {
    "overall_assessment": "근거 부족: LLM 응답을 해석할 수 없음",
    "findings": [],
    "recommended_checks": ["analysis.json의 raw_response를 사람이 직접 확인"],
    "status": "UNKNOWN",
}


def validate_response(raw_text: str) -> dict:
    try:
        data = json.loads(raw_text)
    except json.JSONDecodeError:
        return {**FALLBACK, "raw_response": raw_text}

    if not REQUIRED_KEYS.issubset(data.keys()):
        return {**FALLBACK, "raw_response": raw_text, "parsed_but_incomplete": data}

    for finding in data.get("findings", []):
        for cause in finding.get("likely_causes", []):
            conf = cause.get("confidence")
            if not isinstance(conf, (int, float)) or not (0.0 <= conf <= 1.0):
                cause["confidence"] = None
                cause["confidence_note"] = "범위를 벗어난 값이라 무효 처리"

    data["status"] = "OK"
    return data
