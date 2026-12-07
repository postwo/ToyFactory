"""Claude Code 로 넘길지 판단하고, 시나리오별 기록(최근 원인, 마지막 넘김 시각)을 남긴다."""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

from app.validate import INSUFFICIENT_MARK, top_cause

OLLAMA_FAILED = "OLLAMA_FAILED"
OLLAMA_SKIPPED = "OLLAMA_SKIPPED"
UNKNOWN_CAUSE = "UNKNOWN_CAUSE"
INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"
LOW_CONFIDENCE = "LOW_CONFIDENCE"
REPEATED_FAILURE = "REPEATED_FAILURE"
STOP_CAUSE_MISMATCH = "STOP_CAUSE_MISMATCH"
USER_REQUEST = "USER_REQUEST"   # 사람이 Claude Code 분석을 요청했다

# FR5: 실행을 멈춘 증상 코드(summary.outcome.stopped_by) → 근본 원인 코드로 받아들일 앞부분.
# 2026-11-29: 재료를 못 찾아 멈춘 실행(VISION_NOT_FOUND)에 Ollama 가 CARD_TOO_SMALL 같은 다른 단계 코드를 확신도 높게 냈다.
# 9B 모델은 근거가 부족해도 확신도를 높게 매겨, 확신도만으로는 넘기지 못한다. 그래서 단계가 맞지 않으면 넘긴다.
# 여기 없는 증상(TOOL_FAILED, SDK_ERROR 등 원인을 말하지 않는 것)은 보지 않는다.
STOP_FAMILIES: dict[str, tuple[str, ...]] = {
    "VISION_": ("VISION_", "COLOR_", "TRAY_", "CAMERA_", "LIGHT", "ITEM_", "OCCLU"),
    "CARD_": ("CARD_", "CAMERA_", "LIGHT"),
    "FACE_": ("FACE_", "ORIENT", "VISION_", "PATTERN"),
    "ORIENT_": ("FACE_", "ORIENT", "VISION_", "PATTERN"),
    "KITBOX_": ("KITBOX_", "PLACE_", "LIMO_", "VISION_", "CAMERA_"),
    "LIMO_": ("LIMO_", "KITBOX_"),
    "GRIPPER_": ("GRIPPER_", "GRIP_", "GRASP_", "FACE_", "TRAY_", "VISION_"),
    "GRASP_": ("GRIPPER_", "GRIP_", "GRASP_", "FACE_", "TRAY_", "VISION_"),
}


def stop_cause_mismatch(summary: dict | None, cause: str) -> bool:
    """멈춘 증상과 1순위 원인이 다른 단계면 True. FR5 요약에만 쓴다."""
    if not summary or summary.get("robot") != "fr5" or not cause or cause in ("UNKNOWN", "NONE"):
        return False
    stopped = ((summary.get("outcome") or {}).get("stopped_by") or "").upper()
    for prefix, allowed in STOP_FAMILIES.items():
        if stopped.startswith(prefix):
            return not cause.upper().startswith(allowed)
    return False


def escalation_reasons(analysis: dict | None, ollama_error: str | None, previous_causes: list[str],
                       *, confidence_below: float, repeat_n: int, summary: dict | None = None) -> list[str]:
    if analysis is None:
        return [OLLAMA_FAILED if ollama_error else OLLAMA_SKIPPED]
    reasons = []
    cause, conf, sufficient = top_cause(analysis)
    if cause == "UNKNOWN":
        reasons.append(UNKNOWN_CAUSE)
    if INSUFFICIENT_MARK in analysis.get("overall_assessment", "") or not sufficient:
        reasons.append(INSUFFICIENT_EVIDENCE)
    if conf is None or conf < confidence_below:
        reasons.append(LOW_CONFIDENCE)
    # 이번 결과까지 포함해 같은 원인이 repeat_n 회 연속인지
    recent = previous_causes[-(repeat_n - 1):] if repeat_n > 1 else []
    if cause != "UNKNOWN" and len(recent) == repeat_n - 1 and all(c == cause for c in recent):
        reasons.append(REPEATED_FAILURE)
    if stop_cause_mismatch(summary, cause):
        reasons.append(STOP_CAUSE_MISMATCH)
    return reasons


def review_reason(summary: dict | None, reasons: list[str], source: str) -> str | None:
    """사람이 증거 사진을 보고 확인해야 하는 이유. 없으면 None.
    비상정지(이동 중 멈춤)는 사람이 위험을 보고 멈춘 것이라 원인이 미묘한데, 9B 모델은 근거가 없어도 확신도를
    높게 매긴다 (2026-11-29: 오렌지 무늬 면 → TRAY_CAMERA_OFFSET 0.95, 칸 위치 문제 → FACE_MISJUDGED 0.95).
    그래서 LLM 이 확신해도 코드가 '확인 필요' 를 붙인다. Claude Code 는 사람이 대시보드에서 요청할 때만 쓴다."""
    stop = ((summary or {}).get("outcome") or {}).get("motion_stopped_midway")
    if (summary or {}).get("robot") == "fr5" and stop and not stop.get("estop_reason_by_human"):
        return "비상정지로 멈췄는데 누른 사람이 남긴 이유가 없음 — 증거 사진을 보고 원인을 확인"
    if reasons and source != "claude_code":
        return "넘김 조건(" + ", ".join(reasons) + ")에 걸렸지만 Claude Code 분석을 하지 않음 — 결과를 확인"
    return None


class ScenarioState:
    """시나리오별 최근 원인과 Claude Code 호출 시각. 파일에 저장해 재시작 후에도 한도를 지킨다."""

    KEEP = 10

    def __init__(self, path: Path | None, clock=time.time):
        self.path = path
        self.clock = clock
        self._lock = threading.Lock()
        self._data: dict = {"scenarios": {}}
        if path and path.exists():
            try:
                self._data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                self._data = {"scenarios": {}}

    def _entry(self, scenario: str) -> dict:
        return self._data["scenarios"].setdefault(scenario, {"causes": [], "last_claude_at": None})

    def previous_causes(self, scenario: str) -> list[str]:
        with self._lock:
            return list(self._entry(scenario)["causes"])

    def claude_wait_s(self, scenario: str, cooldown_s: float) -> float:
        """0 이면 지금 넘길 수 있다. 아니면 남은 대기 시간(초)."""
        with self._lock:
            last = self._entry(scenario)["last_claude_at"]
        return 0.0 if last is None else max(0.0, last + cooldown_s - self.clock())

    def mark_claude(self, scenario: str) -> None:
        with self._lock:
            self._entry(scenario)["last_claude_at"] = self.clock()
            self._save()

    def record_cause(self, scenario: str, cause: str) -> None:
        with self._lock:
            causes = self._entry(scenario)["causes"]
            causes.append(cause)
            del causes[:-self.KEEP]
            self._save()

    def _save(self) -> None:
        if not self.path:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.path)
