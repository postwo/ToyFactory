"""AI 서버 (4단계): 실패 원인 분석. ROS 의존성 없음.

POST /analyze: 프롬프트(rosbag 요약 포함)를 받아 Ollama → Claude Code → 규칙 기반 순으로 분석
GET  /health : Ollama 연결, Claude Code 사용 가능 여부, 대기열 길이
GET  /runs   : 저장된 분석 결과 목록 (runs/*/results/analysis.json, 대시보드 LLM 분석 화면용)
GET  /runs/{name}: 실행 하나의 요약·분석 결과·코드 수정 기록
POST /chat   : 저장된 실행에 대해 Claude Code 에 질문 (읽기 전용, 대시보드 Claude Code 탭)
POST /voice/*  : 대시보드 AI 대화 (app/voice_api.py): 녹음 → 글자, 글자 → 의도, 답 → 소리

실행: uvicorn app.main:app --host 127.0.0.1 --port 8001   (server/ai_server 에서)
"""
from __future__ import annotations

import hmac
import logging
import os
import time
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from app.analyzer import Analyzer, LlmGate, QueueFull
from app.chat import ChatError, ClaudeChat
from app.claude_cli import ClaudeCli
from app.claude_code_client import ClaudeCodeClient
from app.config import BASE_DIR, load_config, resolve_path
from app.escalation import ScenarioState
from app.ollama_client import OllamaClient
from app.runs import RunBusy, RunNotFound, add_note, append_chat, evidence_file, get_run, list_runs, start_analysis
from app.schemas import AnalyzeRequest, AnalyzeResponse, ChatRequest, ChatTurn, NoteRequest, RerunRequest
from app.schedule import Schedule
from app.synthesizer import Synthesizer
from app.transcriber import Transcriber
from app.voice import VoiceInterpreter
from app.voice_api import voice_router
from app.weather import Weather

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def create_app(cfg: dict | None = None, *, ollama: OllamaClient | None = None,
               claude: ClaudeCodeClient | None = None, state: ScenarioState | None = None,
               chat: ClaudeChat | None = None,
               voice: VoiceInterpreter | None = None, transcriber: Transcriber | None = None,
               synthesizer: Synthesizer | None = None,
               weather: Weather | None = None, schedule: Schedule | None = None) -> FastAPI:
    cfg = cfg or load_config()
    ollama = ollama or OllamaClient(cfg["ollama"])
    claude = claude or ClaudeCodeClient(cfg["claude_code"])
    state = state or ScenarioState(resolve_path(cfg["analysis"]["state_file"]))
    analyzer = Analyzer(cfg, ollama, claude, state)
    gate = LlmGate(int(cfg["queue"]["max_waiting"]), float(cfg["queue"]["wait_timeout_s"]))
    voice_cfg = cfg.get("voice", {})
    voice = voice or VoiceInterpreter(voice_cfg, ClaudeCli(cfg["claude_code"].get("command", "claude")))
    transcriber = transcriber or Transcriber(voice_cfg.get("stt", {}), list(voice.fruits.values()), voice.name)
    started = time.monotonic()
    auth_cfg = cfg["auth"]

    def check_auth(request: Request) -> None:
        allowed = auth_cfg.get("allowed_ips") or []
        client_ip = request.client.host if request.client else ""
        if allowed and client_ip not in allowed:
            raise HTTPException(403, f"허용되지 않은 IP: {client_ip}")
        token = os.environ.get(auth_cfg["token_env"], "")
        if not token:
            raise HTTPException(503, f"{auth_cfg['token_env']} 환경변수가 설정되지 않음")
        given = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
        if not hmac.compare_digest(given.encode(), token.encode()):
            raise HTTPException(401, "토큰이 맞지 않음")

    app = FastAPI(title="glr ai_server")
    runs_dir = resolve_path(cfg.get("runs", {}).get("dir", "../../runs"))
    chat = chat or ClaudeChat(cfg["claude_code"], BASE_DIR.parent.parent, runs_dir)
    origins = cfg.get("cors", {}).get("allow_origins") or []
    if origins:
        # 대시보드(브라우저)가 /runs 를 읽을 수 있게 한다. 토큰 검사는 그대로 한다.
        app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["GET", "POST"],
                           allow_headers=["Authorization", "Content-Type"])

    @app.get("/health")
    def health() -> dict:
        connected, model_ready = ollama.ping()
        return {
            "status": "ok",
            "uptime_s": round(time.monotonic() - started, 1),
            "ollama_connected": connected,
            "ollama_model": ollama.model,
            "ollama_model_ready": model_ready,
            "claude_code_available": bool(cfg["claude_code"].get("enabled")) and claude.available(),
            "gpu_free_mb": None,   # Ollama 가 다른 PC 에 있어 여기서는 재지 않는다
            "queue_length": gate.queue_length,
        }

    # 동기 함수라 FastAPI 스레드풀에서 돈다. LLM 호출 동안 다른 요청(/health 등)을 막지 않는다.
    @app.post("/analyze", response_model=AnalyzeResponse, dependencies=[Depends(check_auth)])
    def analyze(req: AnalyzeRequest) -> AnalyzeResponse:
        limit = int(cfg["analysis"]["max_prompt_chars"])
        if len(req.prompt) > limit:
            raise HTTPException(413, f"프롬프트가 {len(req.prompt)}자로 한도 {limit}자를 넘음")
        try:
            with gate:
                return analyzer.run(req)
        except QueueFull as exc:
            raise HTTPException(429, str(exc)) from exc

    @app.get("/runs", dependencies=[Depends(check_auth)])
    def runs() -> dict:
        return {"runs": list_runs(runs_dir)}

    @app.get("/runs/{name}", dependencies=[Depends(check_auth)])
    def run(name: str) -> dict:
        try:
            return get_run(runs_dir, name)
        except RunNotFound as exc:
            raise HTTPException(404, f"분석 결과 없음: {exc}") from exc

    @app.get("/runs/{name}/evidence/{file}", dependencies=[Depends(check_auth)])
    def evidence(name: str, file: str) -> FileResponse:
        """증거 사진 (runs/<실행>/evidence/*.jpg). 대시보드가 토큰을 붙여 받아 화면에 띄운다."""
        try:
            return FileResponse(evidence_file(runs_dir, name, file), media_type="image/jpeg",
                                headers={"Cache-Control": "no-cache"})
        except RunNotFound as exc:
            raise HTTPException(404, f"사진 없음: {exc}") from exc

    def worker_python() -> Path:
        # venv 의 python 은 시스템 python 을 가리키는 링크라 링크를 풀면(resolve) venv 밖에서 돈다 → 경로만 합친다
        python = Path(cfg["analysis"].get("worker_python", "../../analysis/.venv/bin/python"))
        python = python if python.is_absolute() else Path(os.path.normpath(BASE_DIR / python))
        if not python.is_file():
            raise HTTPException(500, f"분석 venv 가 없습니다 ({python}). 저장소 루트에서: python3 -m venv analysis/.venv && "
                                     "analysis/.venv/bin/pip install -r analysis/requirements.txt")
        return python

    @app.post("/runs/{name}/notes", dependencies=[Depends(check_auth)])
    def note(name: str, req: NoteRequest) -> dict:
        """대시보드에서 사람 메모(비상정지 이유 등) 남기기. 프롬프트를 다시 만들고 상태를 '다시 분석 필요' 로 바꾼다."""
        try:
            return add_note(runs_dir, name, text=req.text, kind=req.kind, item=req.item, python=str(worker_python()),
                            repo_root=BASE_DIR.parent.parent)
        except RunNotFound as exc:
            raise HTTPException(404, f"실행 없음: {exc}") from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        except RuntimeError as exc:
            raise HTTPException(500, f"메모를 남기지 못함: {exc}") from exc

    @app.post("/runs/{name}/chat", dependencies=[Depends(check_auth)])
    def save_chat(name: str, turn: ChatTurn) -> dict:
        """대시보드 대화 한 줄(질문·Ollama 답·Claude 답)을 runs/<실행>/results/chat.jsonl 에 남긴다. GET /runs/{name} 의 chat 으로 돌려준다."""
        try:
            return append_chat(runs_dir, name, turn.model_dump())
        except RunNotFound as exc:
            raise HTTPException(404, f"실행 없음: {exc}") from exc

    @app.post("/runs/{name}/analyze", status_code=202, dependencies=[Depends(check_auth)])
    def rerun(name: str, req: RerunRequest) -> dict:
        """대시보드 "다시 분석"(평소 규칙: Ollama → 필요하면 Claude) / "Claude로 분석"(claude=true).
        백그라운드로 돌리고 바로 돌아온다. 진행은 GET /runs/{name} 의 state 로 본다."""
        acfg = cfg["analysis"]
        python = worker_python()
        try:
            return start_analysis(runs_dir, name, claude=req.claude, python=str(python),
                                  repo_root=BASE_DIR.parent.parent,
                                  self_url=acfg.get("self_url", "http://127.0.0.1:8001"))
        except RunNotFound as exc:
            raise HTTPException(404, f"실행 없음: {exc}") from exc
        except RunBusy as exc:
            raise HTTPException(409, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.post("/chat", dependencies=[Depends(check_auth)])
    def chat_endpoint(req: ChatRequest) -> dict:
        try:
            with gate:
                return chat.ask(req.run, req.message, req.session_id)
        except RunNotFound as exc:
            raise HTTPException(404, f"분석 결과 없음: {exc}") from exc
        except QueueFull as exc:
            raise HTTPException(429, str(exc)) from exc
        except ChatError as exc:
            raise HTTPException(502, f"Claude Code: {exc}") from exc

    synthesizer = synthesizer or Synthesizer(voice_cfg.get("tts", {}))
    weather = weather or Weather(voice_cfg.get("weather", {}))
    schedule_file = voice_cfg.get("schedule", {}).get("file")
    schedule = schedule or Schedule(resolve_path(schedule_file) if schedule_file else None)
    app.include_router(voice_router(voice_cfg, voice, transcriber, synthesizer, weather, schedule, check_auth))
    return app


app = create_app()
