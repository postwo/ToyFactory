"""분석 흐름: Ollama 1차 → 넘김 조건이면 Claude Code 2차 → 둘 다 안 되면 규칙 기반 대체.

분석이 어떻게 실패해도 예외를 밖으로 던지지 않고 결과를 돌려준다 (시나리오 판정은 바꾸지 않는다).
"""
from __future__ import annotations

import logging
import threading
import time

from app.claude_code_client import ClaudeCodeClient, ClaudeCodeError
from app.escalation import ScenarioState, escalation_reasons
from app.ollama_client import OllamaClient, OllamaError
from app.rules import analyze_by_rules
from app.schemas import AnalyzeRequest, AnalyzeResponse, Attempt
from app.validate import top_cause

log = logging.getLogger("ai_server")


class QueueFull(RuntimeError):
    pass


class LlmGate:
    """LLM 호출을 한 번에 하나로 제한한다. 대기 수가 넘치거나 오래 기다리면 QueueFull."""

    def __init__(self, max_waiting: int, wait_timeout_s: float):
        self._sem = threading.Semaphore(1)
        self._lock = threading.Lock()
        self.max_waiting = max_waiting
        self.wait_timeout_s = wait_timeout_s
        self.waiting = 0
        self.running = 0

    def __enter__(self):
        with self._lock:
            if self.waiting >= self.max_waiting:
                raise QueueFull(f"대기 요청이 {self.waiting}개로 가득 참")
            self.waiting += 1
        acquired = self._sem.acquire(timeout=self.wait_timeout_s)
        with self._lock:
            self.waiting -= 1
            if acquired:
                self.running += 1
        if not acquired:
            raise QueueFull(f"{self.wait_timeout_s:.0f}초 안에 차례가 오지 않음")
        return self

    def __exit__(self, *exc):
        with self._lock:
            self.running -= 1
        self._sem.release()
        return False

    @property
    def queue_length(self) -> int:
        with self._lock:
            return self.waiting + self.running


def _ms(start: float) -> int:
    return int((time.monotonic() - start) * 1000)


class Analyzer:
    def __init__(self, cfg: dict, ollama: OllamaClient, claude: ClaudeCodeClient, state: ScenarioState):
        self.cfg = cfg
        self.ollama = ollama
        self.claude = claude
        self.state = state
        self.claude_cfg = cfg["claude_code"]
        self.analysis_cfg = cfg["analysis"]

    def run(self, req: AnalyzeRequest) -> AnalyzeResponse:
        attempts: list[Attempt] = []

        # 1) Ollama
        ollama_result, ollama_error = None, None
        if req.robot_busy and self.cfg.get("skip_ollama_while_robot_busy"):
            attempts.append(Attempt(stage="ollama", ok=False, skipped=True, error="로봇 동작 중이라 건너뜀"))
        else:
            start = time.monotonic()
            try:
                ollama_result = self.ollama.analyze(req.prompt)
                attempts.append(Attempt(stage="ollama", ok=True, latency_ms=_ms(start)))
            except OllamaError as exc:
                ollama_error = str(exc)
                attempts.append(Attempt(stage="ollama", ok=False, error=ollama_error, latency_ms=_ms(start)))
                log.warning("Ollama 실패 (%s): %s", req.run_id, ollama_error)

        # 2) 넘김 조건
        reasons = escalation_reasons(
            ollama_result, ollama_error, self.state.previous_causes(req.scenario),
            confidence_below=float(self.analysis_cfg["escalate_confidence_below"]),
            repeat_n=int(self.analysis_cfg["repeat_failures_to_escalate"]),
        )
        claude_result = self._claude(req, attempts) if reasons else None

        # 3) 최종 결과 선택
        if claude_result is not None:
            source, analysis = "claude_code", claude_result
        elif ollama_result is not None:
            source, analysis = "ollama", ollama_result
        else:
            why = "; ".join(a.error for a in attempts if a.error) or "LLM 결과 없음"
            source, analysis = "rules", analyze_by_rules(req.summary, why)

        cause, conf, _ = top_cause(analysis)
        self.state.record_cause(req.scenario, cause)
        log.info("분석 완료 run=%s scenario=%s source=%s cause=%s conf=%s reasons=%s",
                 req.run_id, req.scenario, source, cause, conf, reasons)
        return AnalyzeResponse(
            run_id=req.run_id, scenario=req.scenario, source=source, analysis=analysis,
            top_cause=cause, top_confidence=conf, escalated=bool(reasons),
            escalation_reasons=reasons, attempts=attempts,
        )

    def _claude(self, req: AnalyzeRequest, attempts: list[Attempt]) -> dict | None:
        if not self.claude_cfg.get("enabled", False):
            attempts.append(Attempt(stage="claude_code", ok=False, skipped=True, error="설정에서 꺼짐"))
            return None
        if not self.claude.available():
            attempts.append(Attempt(stage="claude_code", ok=False, skipped=True,
                                    error=f"'{self.claude.command}' 명령을 찾을 수 없음"))
            return None
        wait_s = self.state.claude_wait_s(req.scenario, float(self.claude_cfg["scenario_cooldown_s"]))
        if wait_s > 0:
            attempts.append(Attempt(stage="claude_code", ok=False, skipped=True,
                                    error=f"호출 한도: 같은 시나리오는 {wait_s:.0f}초 뒤 다시 넘길 수 있음"))
            return None
        # 실패해도 한 번 쓴 것으로 센다 (구독 사용량 보호)
        self.state.mark_claude(req.scenario)
        start = time.monotonic()
        try:
            result = self.claude.analyze(req.prompt)
            attempts.append(Attempt(stage="claude_code", ok=True, latency_ms=_ms(start)))
            return result
        except ClaudeCodeError as exc:
            attempts.append(Attempt(stage="claude_code", ok=False, error=str(exc), latency_ms=_ms(start)))
            log.warning("Claude Code 실패 (%s): %s", req.run_id, exc)
            return None
