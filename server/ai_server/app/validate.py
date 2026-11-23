"""LLM 응답을 검사하고 1순위 원인을 뽑는다."""
from __future__ import annotations

import json

INSUFFICIENT_MARK = "근거 부족"


class FormatError(ValueError):
    pass


def validate_result(raw: str | dict) -> dict:
    """형식이 틀리면 FormatError. 확신도가 0~1 밖이면 None 으로 바꾸고 표시한다."""
    if isinstance(raw, str):
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise FormatError(f"JSON 해석 실패: {exc}") from exc
    else:
        data = raw
    if not isinstance(data, dict):
        raise FormatError("최상위가 객체가 아님")
    if not isinstance(data.get("overall_assessment"), str):
        raise FormatError("overall_assessment 없음")
    if not isinstance(data.get("findings"), list) or not isinstance(data.get("recommended_checks"), list):
        raise FormatError("findings 또는 recommended_checks 가 목록이 아님")
    for finding in data["findings"]:
        if not isinstance(finding, dict) or not isinstance(finding.get("likely_causes"), list):
            raise FormatError("findings 항목 형식 오류")
        for cause in finding["likely_causes"]:
            if not isinstance(cause, dict) or not isinstance(cause.get("cause_code"), str):
                raise FormatError("likely_causes 항목 형식 오류")
            conf = cause.get("confidence")
            if isinstance(conf, bool) or not isinstance(conf, (int, float)) or not 0.0 <= conf <= 1.0:
                cause["confidence"] = None
                cause["confidence_note"] = "범위를 벗어난 값이라 무효 처리"
    data["status"] = "OK"
    return data


def top_cause(analysis: dict) -> tuple[str, float | None, bool]:
    """(1순위 원인 코드, 확신도, 근거 충분 여부). 원인이 없으면 UNKNOWN."""
    best: tuple[str, float | None, bool] = ("UNKNOWN", None, False)
    best_conf = -1.0
    for finding in analysis.get("findings", []):
        sufficient = bool(finding.get("evidence_sufficient", False))
        for cause in finding.get("likely_causes", []):
            conf = cause.get("confidence")
            score = conf if isinstance(conf, (int, float)) else 0.0
            if score > best_conf:
                best_conf = score
                best = (str(cause.get("cause_code") or "UNKNOWN").upper(), conf, sufficient)
    return best
