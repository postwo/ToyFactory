"""Ollama(PC 1)를 HTTP로 호출한다. 주소는 하드코딩하지 않고 환경변수로 받는다."""
from __future__ import annotations

import json
import os
import time

import requests

DEFAULT_HOST = "http://127.0.0.1:11434"
DEFAULT_MODEL = "qwen3.5:9b"
DEFAULT_NUM_CTX = 8192
MAX_RETRIES = 2
TIMEOUT_S = 60


def call_ollama(prompt: str, *, host: str | None = None, model: str | None = None) -> tuple[str, str]:
    """Ollama /api/chat 호출. 실패 시 MAX_RETRIES번 재시도하고, 그래도 실패하면 예외를 던진다.

    반환값: (content, raw_response_text)
      - content: message.content만 꺼낸 것 (분석에 쓰는 값)
      - raw_response_text: Ollama가 실제로 보낸 HTTP 응답 원문 그대로 (디버깅/보존용)
    """
    host = host or os.environ.get("OLLAMA_HOST", DEFAULT_HOST)
    model = model or os.environ.get("OLLAMA_MODEL", DEFAULT_MODEL)
    url = f"{host.rstrip('/')}/api/chat"

    payload = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "stream": False,
        "think": False,
        "format": "json",
        "options": {"temperature": 0, "num_ctx": DEFAULT_NUM_CTX},
    }

    last_error: Exception | None = None
    for attempt in range(1 + MAX_RETRIES):
        try:
            resp = requests.post(url, json=payload, timeout=TIMEOUT_S)
            resp.raise_for_status()
            raw_text = resp.text
            content = resp.json()["message"]["content"]
            return content, raw_text
        except Exception as exc:  # 네트워크/타임아웃/HTTP 에러 모두 재시도 대상
            last_error = exc
            if attempt < MAX_RETRIES:
                time.sleep(2)
    raise RuntimeError(f"Ollama 호출 실패 ({url}, model={model}): {last_error}") from last_error


if __name__ == "__main__":
    import sys

    prompt_text = sys.stdin.read() if not sys.argv[1:] else open(sys.argv[1], encoding="utf-8").read()
    content, raw_text = call_ollama(prompt_text)
    print(content)
