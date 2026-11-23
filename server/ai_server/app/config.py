"""설정 YAML 을 읽는다. 값은 여기서 바꾸지 않고 config/ai_server.yaml 에서 바꾼다."""
from __future__ import annotations

import os
from pathlib import Path

import yaml

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_PATH = BASE_DIR / "config" / "ai_server.yaml"


def load_config(path: Path | None = None) -> dict:
    with open(path or CONFIG_PATH, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    host = os.environ.get("OLLAMA_HOST")
    if host:
        cfg["ollama"]["url"] = host if host.startswith("http") else f"http://{host}"
    return cfg


def resolve_path(value: str) -> Path:
    """설정의 상대 경로는 server/ai_server 기준으로 푼다."""
    p = Path(value)
    return p if p.is_absolute() else (BASE_DIR / p).resolve()
