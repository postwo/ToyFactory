"""규칙 기반 대체. Ollama 와 Claude Code 를 모두 못 쓸 때 요약 JSON 만으로 결과를 만든다.

판정은 보수적으로 한다: 확신도를 낮게 두고, 근거는 항상 '불충분'으로 표시한다.
"""
from __future__ import annotations

RULE_CONFIDENCE = 0.3

# analysis/summarize.py 의 anomalies[].metric → 원인 코드
METRIC_CAUSES = {
    "limo_status.error_code": ("LIMO_ERROR_CODE", "LIMO 상태에 0이 아닌 오류 코드가 기록됨"),
    "scan.close_obstacle_ratio": ("OBSTACLE", "라이다에서 근접 장애물 비율이 기준(5%)을 넘음"),
    "scan.no_valid_range_ratio": ("LIDAR_NO_DATA", "유효한 라이다 거리값이 없는 프레임 비율이 기준(10%)을 넘음"),
    "diagnostics.ERROR": ("DIAGNOSTICS_ERROR", "/diagnostics 에 ERROR 수준 상태가 있음"),
    "diagnostics.WARN": ("DIAGNOSTICS_WARN", "/diagnostics 에 WARN 수준 상태가 있음"),
    # FR5 (analysis/summarize_fr5.py)
    "fr5.vision.card_unrecognized": ("CARD_UNKNOWN", "카드 인식 특징점이 기준(25)에 못 미침"),
    "fr5.vision.card_small": ("CARD_TOO_SMALL", "카드가 화면에서 기준(300 px)보다 작게 보임"),
    "fr5.vision.tray_low_confidence": ("VISION_LOW_CONFIDENCE", "트레이 과일 인식 신뢰도가 기준(0.6)보다 낮음"),
    "fr5.vision.tray_position_shift": ("VISION_POSE_ERROR", "다시 인식한 과일 위치가 처음과 3 mm 넘게 다름"),
    "fr5.gripper.holding_lost": ("DROP_IN_CARRY", "놓기 단계가 아닌데 그리퍼가 잡은 상태를 잃음"),
    "fr5.grip.shallow": ("GRIP_TOO_SHALLOW", "잡은 깊이가 기준(8 mm)보다 얕음"),
    "fr5.carry.fast": ("CARRY_SPEED_HIGH", "운반 속도가 기준(40 %)보다 빠름"),
    "fr5.place.error": ("PLACE_POSE_ERROR", "놓은 위치 오차가 기준(3 mm)을 넘음"),
    "fr5.controller.error_code": ("FR5_CONTROLLER_ERROR", "FR5 컨트롤러에 0이 아닌 오류 코드가 기록됨"),
}
# 요약 안에 이 키로 원인 코드가 직접 들어 있으면 그대로 쓴다 (상태 머신의 실패 원인 등)
DIRECT_KEYS = ("cause_code", "fail_reason", "error_code")


def _direct_codes(node, found: list[str], depth: int = 0) -> None:
    if depth > 6:
        return
    if isinstance(node, dict):
        for key, value in node.items():
            if key in DIRECT_KEYS and isinstance(value, str) and value.strip():
                code = value.strip().upper()
                if code not in found and code not in ("OK", "NONE", "UNKNOWN"):
                    found.append(code)
            else:
                _direct_codes(value, found, depth + 1)
    elif isinstance(node, list):
        for item in node:
            _direct_codes(item, found, depth + 1)


def analyze_by_rules(summary: dict, reason: str) -> dict:
    findings = []
    direct: list[str] = []
    _direct_codes(summary, direct)
    for code in direct:
        findings.append({
            "anomaly": f"요약에 기록된 실패 원인 {code}",
            "likely_causes": [{"cause_code": code, "explanation": "요약에 원인 코드가 직접 기록됨",
                               "confidence": RULE_CONFIDENCE}],
            "evidence_sufficient": False,
        })
    for item in summary.get("anomalies", []) or []:
        metric = item.get("metric") if isinstance(item, dict) else None
        if metric in METRIC_CAUSES:
            code, why = METRIC_CAUSES[metric]
            findings.append({
                "anomaly": metric,
                "likely_causes": [{"cause_code": code, "explanation": why,
                                   "confidence": RULE_CONFIDENCE}],
                "evidence_sufficient": False,
            })
    assessment = (f"근거 부족: LLM 분석을 쓰지 못해 규칙으로만 판정함 ({reason})" if findings
                  else f"근거 부족: LLM 분석을 쓰지 못했고 규칙에 맞는 징후도 없음 ({reason})")
    return {
        "overall_assessment": assessment,
        "findings": findings,
        "recommended_checks": ["Ollama·Claude Code 연결 상태를 확인하고 다시 분석",
                               "analysis.json 의 summary 를 사람이 직접 확인"],
        "status": "RULES",
    }
