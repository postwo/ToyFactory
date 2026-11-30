"""글을 소리(MP3)로 바꾼다 (edge-tts).

- 온라인 서비스를 쓰므로 읽는 문장이 Microsoft 서버로 간다. 비공식 사용이라 예고 없이 막힐 수 있다
- 소리는 메모리에서만 다루고 저장하지 않는다
- edge-tts 가 없는 환경에서도 서버의 다른 기능은 동작한다 (처음 쓸 때 불러온다)
"""
from __future__ import annotations

import asyncio
import logging

log = logging.getLogger("ai_server.tts")
MEDIA_TYPE = "audio/mpeg"


class SynthesisError(RuntimeError):
    pass


async def edge_chunks(text: str, cfg: dict):
    import edge_tts   # 선택 의존성이라 처음 쓸 때 불러온다
    speech = edge_tts.Communicate(text, cfg["voice"], rate=cfg.get("rate", "+0%"), pitch=cfg.get("pitch", "+0Hz"))
    async for chunk in speech.stream():
        if chunk["type"] == "audio":
            yield chunk["data"]


class Synthesizer:
    def __init__(self, cfg: dict, source=edge_chunks):
        self.cfg = cfg
        self.enabled = bool(cfg.get("enabled"))
        self.max_chars = int(cfg.get("max_chars", 500))
        self.timeout_s = float(cfg.get("timeout_s", 15))
        self.retries = int(cfg.get("retries", 1))
        self._source = source   # 시험에서 가짜 소리를 끼운다

    async def synthesize(self, text: str) -> bytes:
        text = text.strip()
        if not text:
            raise ValueError("읽을 글이 비어 있음")
        if len(text) > self.max_chars:
            raise ValueError(f"글이 {len(text)}자로 한도 {self.max_chars}자를 넘음")
        if not self.enabled:
            raise SynthesisError("음성 합성이 꺼져 있음 (voice.tts.enabled)")

        # 온라인 서비스가 가끔 실패해서 몇 번 더 시도한다
        for attempt in range(1, self.retries + 2):
            try:
                return await self._once(text)
            except SynthesisError as exc:
                log.warning("합성 실패 %d/%d: %s", attempt, self.retries + 1, exc)
                error = exc
        raise error

    async def _once(self, text: str) -> bytes:
        async def collect() -> bytes:
            return b"".join([chunk async for chunk in self._source(text, self.cfg)])

        try:
            audio = await asyncio.wait_for(collect(), self.timeout_s)
        except asyncio.TimeoutError as exc:
            raise SynthesisError(f"시간 초과 ({self.timeout_s:.0f}s)") from exc
        except Exception as exc:   # 접속·서비스 오류의 형식이 여러 가지다
            raise SynthesisError(f"합성 실패: {exc}") from exc
        if not audio:
            raise SynthesisError("소리가 오지 않음")
        return audio
