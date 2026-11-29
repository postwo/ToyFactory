"""Ollama /api/chat 호출 (다른 PC, HTTP). 출력은 JSON 스키마로 강제한다."""
from __future__ import annotations

import time

import httpx

from app.schemas import RESULT_SCHEMA
from app.validate import FormatError, validate_result


class OllamaError(RuntimeError):
    pass


class OllamaClient:
    def __init__(self, cfg: dict, transport: httpx.BaseTransport | None = None):
        self.url = cfg["url"].rstrip("/")
        self.model = cfg["model"]
        self.timeout_s = float(cfg.get("timeout_s", 60))
        self.retries = int(cfg.get("retries", 2))
        self.num_ctx = int(cfg.get("num_ctx", 8192))
        self.num_ctx_images = int(cfg.get("num_ctx_images", 16384))   # 사진이 붙으면 (사진 한 장이 수천 토큰)
        self.retry_delay_s = 2.0
        self._transport = transport   # 시험에서 가짜 Ollama 를 끼운다

    def _client(self, timeout: float) -> httpx.Client:
        return httpx.Client(timeout=timeout, transport=self._transport)

    def analyze(self, prompt: str, images_b64: list[str] | None = None) -> dict:
        """검증된 분석 결과를 돌려준다. 재시도 후에도 실패하면 OllamaError.
        images_b64: 사진(base64). 모델이 이미지를 받는 경우만 (qwen3.5:9b 는 vision 지원)."""
        message = {"role": "user", "content": prompt}
        if images_b64:
            message["images"] = images_b64
        payload = {
            "model": self.model,
            "messages": [message],
            "stream": False,
            "think": False,
            "format": RESULT_SCHEMA,
            "options": {"temperature": 0, "num_ctx": self.num_ctx_images if images_b64 else self.num_ctx},
        }
        last_error = "알 수 없음"
        for attempt in range(1 + self.retries):
            try:
                with self._client(self.timeout_s) as client:
                    resp = client.post(f"{self.url}/api/chat", json=payload)
                resp.raise_for_status()
                content = resp.json()["message"]["content"]
                return validate_result(content)
            except httpx.TimeoutException as exc:
                last_error = f"시간 초과: {exc}"
            except httpx.HTTPError as exc:
                last_error = f"연결 실패: {exc}"
            except (KeyError, ValueError, TypeError) as exc:   # FormatError 포함
                kind = "형식 오류" if isinstance(exc, FormatError) else "응답 해석 실패"
                last_error = f"{kind}: {exc}"
            if attempt < self.retries:
                time.sleep(self.retry_delay_s)
        raise OllamaError(last_error)

    def ping(self) -> tuple[bool, bool]:
        """(연결됨, 모델 있음). /health 용이라 짧게 기다린다."""
        try:
            with self._client(2.0) as client:
                resp = client.get(f"{self.url}/api/tags")
            resp.raise_for_status()
            names = {m.get("name") for m in resp.json().get("models", [])}
            return True, self.model in names
        except (httpx.HTTPError, ValueError):
            return False, False
