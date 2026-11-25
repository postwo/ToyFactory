"""FR5 실행 로그(runs/<run>/fr5_log/)를 읽는다. 형식은 analysis/fake_fr5_log.py 맨 위 설명을 본다.

ROS 가 필요 없다 (FR5 도구는 ROS 없이 SDK 로 직접 움직이고, 로그도 파일로 남긴다).
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

LOG_DIR = "fr5_log"
SCHEMA = "fr5_log/1"


class Fr5LogError(RuntimeError):
    pass


@dataclass
class Fr5Log:
    meta: dict
    events: list[dict] = field(default_factory=list)
    samples: list[dict] = field(default_factory=list)
    vision: list[dict] = field(default_factory=list)
    bad_lines: int = 0  # JSON 으로 못 읽은 줄 (기록 중 끊긴 마지막 줄 등)


def _read_jsonl(path: Path) -> tuple[list[dict], int]:
    if not path.exists():
        return [], 0
    rows, bad = [], 0
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            bad += 1
    rows.sort(key=lambda r: r.get("t", 0.0))
    return rows, bad


def has_fr5_log(run_dir: str | Path) -> bool:
    return (Path(run_dir) / LOG_DIR / "meta.json").exists()


def read_fr5_log(run_dir: str | Path) -> Fr5Log:
    log_dir = Path(run_dir) / LOG_DIR
    meta_path = log_dir / "meta.json"
    if not meta_path.exists():
        raise Fr5LogError(f"FR5 로그가 없음: {meta_path}")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    if meta.get("schema") != SCHEMA:
        raise Fr5LogError(f"모르는 로그 형식 {meta.get('schema')!r} (기대 {SCHEMA})")
    events, b1 = _read_jsonl(log_dir / "events.jsonl")
    samples, b2 = _read_jsonl(log_dir / "samples.jsonl")
    vision, b3 = _read_jsonl(log_dir / "vision.jsonl")
    return Fr5Log(meta, events, samples, vision, b1 + b2 + b3)
