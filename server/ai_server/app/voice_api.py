"""대시보드 "AI 대화" 의 API: 녹음 → 글자(/voice/transcribe), 글자 → 의도(/voice/interpret), 답 → 소리(/voice/speak), 날씨·일정(/voice/weather, /voice/schedule).

말을 읽고 해석하고 소리로 바꾸기만 한다. 로봇·주문에 접근하지 않는다.
"""
from __future__ import annotations

from contextlib import contextmanager

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from starlette.concurrency import run_in_threadpool

from app.analyzer import LlmGate, QueueFull
from app.schedule import Schedule, ScheduleError
from app.schemas import VoiceRequest
from app.synthesizer import MEDIA_TYPE, SynthesisError, Synthesizer
from app.transcriber import TranscribeError, Transcriber
from app.voice import VoiceError, VoiceInterpreter
from app.weather import Weather, WeatherError


@contextmanager
def http_errors(source: str):
    """도메인 예외를 HTTP 상태로 바꾼다."""
    try:
        yield
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except QueueFull as exc:
        raise HTTPException(429, str(exc)) from exc
    except (VoiceError, TranscribeError, SynthesisError, WeatherError, ScheduleError) as exc:
        raise HTTPException(502, f"{source}: {exc}") from exc


def voice_router(cfg: dict, interpreter: VoiceInterpreter, transcriber: Transcriber, synthesizer: Synthesizer,
                 weather: Weather, schedule: Schedule, check_auth) -> APIRouter:
    router = APIRouter(prefix="/voice", dependencies=[Depends(check_auth)])
    # 오래 걸리는 실패 분석 뒤에 줄 서지 않도록 음성은 따로 센다
    waiting, timeout_s = int(cfg.get("max_waiting", 2)), float(cfg.get("timeout_s", 30))
    interpret_gate, transcribe_gate = LlmGate(waiting, timeout_s), LlmGate(waiting, timeout_s)

    @router.post("/interpret")
    def interpret(req: VoiceRequest) -> dict:
        with http_errors("Claude Code"), interpret_gate:
            return interpreter.interpret(req.text, [h.model_dump() for h in req.history])

    def transcribe_now(audio: bytes) -> dict:
        with http_errors("Whisper"), transcribe_gate:
            return transcriber.transcribe(audio)

    @router.post("/transcribe")
    async def transcribe(request: Request) -> dict:
        # 녹음 파일을 본문 그대로 받는다. 한도를 넘으면 다 받기 전에 끊는다.
        audio = bytearray()
        async for chunk in request.stream():
            audio += chunk
            if len(audio) > transcriber.max_bytes:
                raise HTTPException(413, f"녹음이 한도 {transcriber.max_bytes}바이트를 넘음")
        return await run_in_threadpool(transcribe_now, bytes(audio))

    @router.post("/speak")
    async def speak(req: VoiceRequest) -> Response:
        # 네트워크를 기다리기만 하므로 대기열 없이 처리한다
        with http_errors("TTS"):
            audio = await synthesizer.synthesize(req.text)
        return Response(audio, media_type=MEDIA_TYPE)

    @router.get("/weather")
    def get_weather(day: str = "today", place: str | None = Query(None, max_length=60),
                    label: str | None = Query(None, max_length=60)) -> dict:
        with http_errors("날씨"):
            return weather.report(day, place, label)

    @router.get("/schedule")
    def get_schedule(day: str = "today") -> dict:
        with http_errors("일정"):
            return schedule.items(day)

    return router
