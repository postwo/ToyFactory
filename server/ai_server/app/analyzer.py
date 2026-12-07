"""분석 흐름: Ollama 1차 → 넘김 조건이면 Claude Code 2차 → 둘 다 안 되면 규칙 기반 대체.

분석이 어떻게 실패해도 예외를 밖으로 던지지 않고 결과를 돌려준다 (시나리오 판정은 바꾸지 않는다).
"""
from __future__ import annotations

from pathlib import Path

import logging
import threading
import time

from app.claude_code_client import ClaudeCodeClient, ClaudeCodeError
from app.escalation import USER_REQUEST, ScenarioState, escalation_reasons, review_reason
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


MAX_EVIDENCE = 3


def evidence_note(images: list[dict]) -> str:
    """사진이 붙을 때 프롬프트 끝에 더하는 안내. 사진 쪽으로 판단을 끌지 않게 중립적으로 쓴다
    (2026-11-29 시험: "반원 기둥이다" 처럼 모양을 먼저 말해 주면 민무늬 정면 사진도 반원이라고 답했다)."""
    if not images:
        return ""
    lines = ["", "", "## 증거 사진 (이 메시지에 순서대로 붙어 있다)"]
    lines += [f"- 사진 {i}: {img.get('caption', '')}" for i, img in enumerate(images, 1)]
    if any(k in img.get("caption", "") for img in images for k in ("orient", "face")):
        # 방향 확인 사진이 있을 때만 판단 기준을 준다 (놓기 단계 사진에는 넣지 않아 그쪽으로 끌지 않는다).
        # 2026-11-29 시험: 이 기준이 없으면 오렌지 무늬 면 정면 사진을 보고도 VISION_POSE_ERROR 로 답했다.
        lines += ["방향 확인(orient·face) 사진 기준: 그 자세는 그리퍼가 잡으려는 방향 그대로다. 잡을 재료의 카메라 정면에",
                  "재료 그림(줄무늬 등)과 재료 모양 윤곽(반원·별·원 등)이 보이면 손가락이 무늬 면이 아니라 민무늬 면을 잡게 되어",
                  "틀린 방향이고(FACE_MISJUDGED), 정면이 무늬 없는 네모난 옆면이면 방향은 맞다."]
    lines += ["사진을 근거로 쓸 때는 먼저 사진에 실제로 보이는 것(재료, 카메라 정면에 보이는 면의 모양과 무늬, 칸과 재료의 위치)을",
              "anomaly 나 explanation 에 그대로 적고, 그것이 요약과 맞을 때만 원인 근거로 쓴다.",
              "사진과 요약으로 원인을 정할 수 없으면 evidence_sufficient 를 false 로 하고 어느 사진을 사람이 봐야 하는지 recommended_checks 에 적는다."]
    return "\n".join(lines) + "\n"


def _b64(images: list[dict]) -> list[str]:
    import base64
    return [base64.b64encode(Path(img["path"]).read_bytes()).decode() for img in images]


class Analyzer:
    def __init__(self, cfg: dict, ollama: OllamaClient, claude: ClaudeCodeClient, state: ScenarioState):
        self.cfg = cfg
        self.ollama = ollama
        self.claude = claude
        self.state = state
        self.claude_cfg = cfg["claude_code"]
        self.analysis_cfg = cfg["analysis"]
        from app.config import resolve_path
        self.runs_dir = resolve_path(cfg.get("runs", {}).get("dir", "../../runs")).resolve()

    def run(self, req: AnalyzeRequest) -> AnalyzeResponse:
        attempts: list[Attempt] = []

        # 1) Ollama
        ollama_result, ollama_error = None, None
        if req.force_claude:
            attempts.append(Attempt(stage="ollama", ok=False, skipped=True, error="사람이 Claude Code 분석을 요청해 건너뜀"))
        elif req.robot_busy and self.cfg.get("skip_ollama_while_robot_busy"):
            attempts.append(Attempt(stage="ollama", ok=False, skipped=True, error="로봇 동작 중이라 건너뜀"))
        else:
            start = time.monotonic()
            images = self._evidence(req)
            try:
                ollama_result = self.ollama.analyze(req.prompt + evidence_note(images), _b64(images))
                attempts.append(Attempt(stage="ollama", ok=True, latency_ms=_ms(start)))
            except OllamaError as exc:
                ollama_error = str(exc)
                attempts.append(Attempt(stage="ollama", ok=False, error=ollama_error, latency_ms=_ms(start)))
                log.warning("Ollama 실패 (%s): %s", req.run_id, ollama_error)

        # 2) 넘김 조건
        reasons = [USER_REQUEST] if req.force_claude else escalation_reasons(
            ollama_result, ollama_error, self.state.previous_causes(req.scenario),
            confidence_below=float(self.analysis_cfg["escalate_confidence_below"]),
            repeat_n=int(self.analysis_cfg["repeat_failures_to_escalate"]),
            summary=req.summary,
        )
        if reasons and req.no_escalate and not req.force_claude:
            attempts.append(Attempt(stage="claude_code", ok=False, skipped=True, error="시험: 넘기지 않음 (no_escalate)"))
            claude_result = None
        else:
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
        if not req.no_escalate:   # 시험 분석은 연속 원인 기록에 남기지 않는다 (다음 분석의 넘김 판단을 바꾸지 않게)
            self.state.record_cause(req.scenario, cause)
        review = review_reason(req.summary, reasons, source)
        log.info("분석 완료 run=%s scenario=%s source=%s cause=%s conf=%s reasons=%s",
                 req.run_id, req.scenario, source, cause, conf, reasons)
        return AnalyzeResponse(
            run_id=req.run_id, scenario=req.scenario, source=source, analysis=analysis,
            top_cause=cause, top_confidence=conf, escalated=bool(reasons),
            escalation_reasons=reasons, attempts=attempts, needs_review=review is not None, review_reason=review,
        )

    def _evidence(self, req: AnalyzeRequest) -> list[dict]:
        """요청의 증거 사진 중 runs 폴더 안의 jpg/png 만 (다른 파일을 읽게 하지 않는다). 최대 MAX_EVIDENCE 장."""
        out = []
        for e in req.evidence[:MAX_EVIDENCE]:
            try:
                p = Path(str(e.get("path", ""))).resolve()
            except (OSError, RuntimeError):
                continue
            if (p.suffix.lower() in (".jpg", ".jpeg", ".png") and p.is_file() and self.runs_dir in p.parents
                    and p.stat().st_size <= 5_000_000):
                out.append({"path": p, "caption": str(e.get("caption", ""))[:200]})
        return out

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
            result = self.claude.analyze(req.prompt, self._evidence(req))
            attempts.append(Attempt(stage="claude_code", ok=True, latency_ms=_ms(start)))
            return result
        except ClaudeCodeError as exc:
            attempts.append(Attempt(stage="claude_code", ok=False, error=str(exc), latency_ms=_ms(start)))
            log.warning("Claude Code 실패 (%s): %s", req.run_id, exc)
            return None
