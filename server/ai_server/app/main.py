"""AI 서버 골격 (1단계): GET /health 만 제공한다. ROS 의존성 없음.

4단계에서 /analyze 와 Ollama→Claude 분석 로직을 붙인다.
실행: uvicorn app.main:app --host 0.0.0.0 --port 8001   (server/ai_server 에서)
"""
import time
from pathlib import Path

import yaml
from fastapi import FastAPI

CONFIG_PATH = Path(__file__).resolve().parent.parent / "config" / "ai_server.yaml"
_started = time.monotonic()


def load_config() -> dict:
    with open(CONFIG_PATH, encoding="utf-8") as f:
        return yaml.safe_load(f)


app = FastAPI(title="glr ai_server")


@app.get("/health")
def health() -> dict:
    # Ollama 연결, GPU 여유 메모리, 큐 길이는 4단계에서 채운다.
    return {
        "status": "ok",
        "uptime_s": round(time.monotonic() - _started, 1),
        "ollama_connected": None,
        "gpu_free_mb": None,
        "queue_length": 0,
    }
