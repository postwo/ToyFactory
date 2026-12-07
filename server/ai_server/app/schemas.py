"""요청·응답 형식.

분석 결과 형식은 analysis/prompts/cause.md 가 Ollama 에 요구하던 형식과 같다.
Ollama 와 Claude Code 가 같은 형식을 쓰므로 analysis/report.py 를 그대로 쓸 수 있다.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Source = Literal["ollama", "claude_code", "rules"]

# LLM 출력 강제용 JSON 스키마. 숫자 범위는 스키마에 넣지 않고 받은 뒤 검사한다.
RESULT_SCHEMA: dict = {
    "type": "object",
    "properties": {
        "overall_assessment": {"type": "string"},
        "findings": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "anomaly": {"type": "string"},
                    "likely_causes": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "cause_code": {"type": "string"},
                                "explanation": {"type": "string"},
                                "confidence": {"type": "number"},
                            },
                            "required": ["cause_code", "explanation", "confidence"],
                            "additionalProperties": False,
                        },
                    },
                    "evidence_sufficient": {"type": "boolean"},
                },
                "required": ["anomaly", "likely_causes", "evidence_sufficient"],
                "additionalProperties": False,
            },
        },
        "recommended_checks": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["overall_assessment", "findings", "recommended_checks"],
    "additionalProperties": False,
}


class AnalyzeRequest(BaseModel):
    run_id: str = Field(min_length=1, max_length=200)
    scenario: str = Field(min_length=1, max_length=100)
    prompt: str = Field(min_length=1)   # analysis/ 가 만든 프롬프트 원문 (요약 JSON 포함)
    summary: dict = Field(default_factory=dict)   # 규칙 기반 대체에 쓰는 요약 JSON
    # 증거 사진 [{path, caption}]: runs/<실행>/evidence/*.jpg. Claude Code 로 넘길 때만 그 사진들을 읽게 한다.
    evidence: list[dict] = Field(default_factory=list)
    no_escalate: bool = False   # 시험: Claude Code 로 넘기지 않고 넘김 기록(연속 원인)에도 남기지 않는다
    force_claude: bool = False  # 사람이 대시보드에서 "Claude로 분석" 을 눌렀다: Ollama 를 건너뛰고 Claude Code 로
    robot_busy: bool = False


class VoiceTurn(BaseModel):
    role: Literal["user", "assistant"]
    text: str = Field(min_length=1, max_length=1000)


class VoiceRequest(BaseModel):
    """대시보드 AI 대화의 말 한 마디 (POST /voice/interpret, /voice/speak)"""
    text: str = Field(min_length=1, max_length=1000)
    history: list[VoiceTurn] = Field(default_factory=list, max_length=20)   # 이어지는 대화용


class RerunRequest(BaseModel):
    """대시보드 "다시 분석" / "Claude로 분석" (POST /runs/{name}/analyze)"""
    claude: bool = False


class NoteRequest(BaseModel):
    """대시보드에서 사람 메모 남기기 (POST /runs/{name}/notes). 비상정지 이유는 kind estop_reason."""
    text: str = Field(min_length=1, max_length=500)
    kind: Literal["estop_reason", "note"] = "note"
    item: str | None = Field(default=None, max_length=40)


class ChatTurn(BaseModel):
    """대시보드 대화 한 줄 저장 (POST /runs/{name}/chat). 새로고침해도 대화가 남고 두 탭이 이어서 본다."""
    who: Literal["user", "ollama", "claude"]
    to: Literal["ollama", "claude"] | None = None          # 질문이면 보낸 곳
    text: str = Field(min_length=1, max_length=20000)
    at: str | None = Field(default=None, max_length=40)     # 화면에 생긴 시각 (ISO)
    model: str | None = Field(default=None, max_length=80)
    ms: float | None = Field(default=None, ge=0)
    session: str | None = Field(default=None, max_length=64)  # Claude Code 세션 (다시 열 때 대화를 이어가게)


class Attempt(BaseModel):
    stage: Literal["ollama", "claude_code"]
    ok: bool
    skipped: bool = False
    error: str | None = None
    latency_ms: int | None = None


class AnalyzeResponse(BaseModel):
    run_id: str
    scenario: str
    source: Source                 # 최종 결과를 낸 단계
    analysis: dict                 # cause.md 형식 + status
    top_cause: str
    top_confidence: float | None
    escalated: bool                # 넘김 조건에 걸렸는지
    escalation_reasons: list[str]
    attempts: list[Attempt]
    needs_review: bool = False     # 사람이 증거 사진을 보고 확인해야 함 (LLM 결과를 그대로 믿지 말 것)
    review_reason: str | None = None


class ChatRequest(BaseModel):
    """대시보드 Claude Code 탭 질문 (POST /chat)"""
    run: str = Field(min_length=1, max_length=128)
    message: str = Field(min_length=1, max_length=12000)   # 질문 + Claude 가 못 본 Ollama 쪽 앞 대화 (대시보드가 붙임)
    session_id: str | None = Field(default=None, max_length=64)
