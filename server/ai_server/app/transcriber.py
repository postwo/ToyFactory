"""녹음을 글자로 바꾼다 (faster-whisper, 이 PC 에서만).

- 모델은 미리 내려받은 것만 쓰고 실행 중에는 받지 않는다 (local_files_only)
- 녹음은 메모리에서만 다루고 저장하지 않는다
- faster-whisper 가 없는 환경에서도 서버의 다른 기능은 동작한다 (처음 쓸 때 불러온다)
- 한동안 쓰지 않으면 모델을 내려 VRAM·RAM 을 돌려준다 (idle_unload_s)
"""
from __future__ import annotations

import gc
import io
import logging
import threading
import time

from app.gpu_libs import preload_cuda_libraries

log = logging.getLogger("ai_server.stt")


class TranscribeError(RuntimeError):
    pass


def load_whisper(cfg: dict):
    if cfg.get("device") == "cuda":
        preload_cuda_libraries()
    from faster_whisper import WhisperModel   # 무거워서 처음 쓸 때 불러온다
    return WhisperModel(cfg["model"], device=cfg.get("device", "cpu"), compute_type=cfg.get("compute_type", "int8"),
                        local_files_only=True)


class Transcriber:
    def __init__(self, cfg: dict, words: list[str] | None = None, name: str = "", loader=load_whisper,
                 timer=threading.Timer):
        self.cfg = cfg
        self.enabled = bool(cfg.get("enabled"))
        self.max_bytes = int(cfg.get("max_audio_bytes", 2_000_000))
        # 자주 나오는 낱말(AI 이름·과일)을 알려 주면 덜 틀린다
        self.prompt = str(cfg.get("prompt", "")).replace("{fruits}", ", ".join(words or [])).replace("{name}", name)
        self._loader = loader   # 시험에서 가짜 모델을 끼운다
        self._model = None
        self._lock = threading.Lock()
        self.idle_unload_s = float(cfg.get("idle_unload_s", 0))   # 0 = 내리지 않음
        self._new_timer = timer   # 시험에서 가짜 시계를 끼운다
        self._idle = None

    def transcribe(self, audio: bytes) -> dict:
        """반환: {"text", "elapsed_s"}. 말이 없으면 text 는 빈 문자열."""
        if not audio:
            raise ValueError("녹음이 비어 있음")
        if len(audio) > self.max_bytes:
            raise ValueError(f"녹음이 {len(audio)}바이트로 한도 {self.max_bytes}바이트를 넘음")
        if not self.enabled:
            raise TranscribeError("음성 인식이 꺼져 있음 (voice.stt.enabled)")
        started = time.monotonic()
        with self._lock:
            self._cancel_idle()
            model = self._load()
            try:
                segments, _ = model.transcribe(
                    io.BytesIO(audio), language=self.cfg.get("language", "ko"), beam_size=int(self.cfg.get("beam_size", 5)),
                    initial_prompt=self.prompt or None, vad_filter=bool(self.cfg.get("vad_filter", True)),
                    condition_on_previous_text=False)
                # 말소리가 아닐 가능성이 큰 구간은 버린다 (소음을 "네" 로 지어내는 것을 막는다)
                limit = float(self.cfg.get("max_no_speech_prob", 0.6))
                text = "".join(s.text for s in segments if getattr(s, "no_speech_prob", 0.0) <= limit).strip()
            except Exception as exc:   # 디코딩 실패(av)·추론 실패의 형식이 여러 가지다
                raise TranscribeError(f"변환 실패: {exc}") from exc
            finally:
                self._arm_idle()
        return {"text": text, "elapsed_s": round(time.monotonic() - started, 2)}

    @property
    def loaded(self) -> bool:
        return self._model is not None

    def unload(self) -> None:
        """모델을 내린다. 다음에 말이 오면 다시 올린다."""
        with self._lock:
            if self._model is None:
                return
            self._model = None
            gc.collect()   # ctranslate2 는 객체가 사라질 때 GPU 메모리를 돌려준다
            log.info("음성 모델을 내림 (%.0f초 동안 사용 없음)", self.idle_unload_s)

    def _cancel_idle(self) -> None:
        if self._idle is not None:
            self._idle.cancel()
            self._idle = None

    def _arm_idle(self) -> None:
        if self.idle_unload_s > 0:
            self._idle = self._new_timer(self.idle_unload_s, self.unload)
            self._idle.daemon = True
            self._idle.start()

    def _load(self):
        if self._model is None:
            try:
                self._model = self._loader(self.cfg)
            except Exception as exc:
                raise TranscribeError(f"모델을 불러오지 못함 (requirements-voice.txt 설치, 모델 내려받기 확인): {exc}") from exc
        return self._model
