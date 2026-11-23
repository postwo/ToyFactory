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


def escalation_reasons(analysis: dict | None, ollama_error: str | None, previous_causes: list[str],
                       *, confidence_below: float, repeat_n: int) -> list[str]:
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
    return reasons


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
