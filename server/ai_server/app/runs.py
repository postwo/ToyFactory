"""저장된 분석 결과 읽기 (대시보드 LLM 분석 화면용). 읽기만 하고 아무것도 쓰지 않는다.

runs/<run>/results/analysis.json 이 있는 실행만 보여준다 (analysis.analyze 가 만든다).
    results/fix.md   코드 수정 기록 (analysis/fix.py, 있으면)
    fr5_log/         FR5 실행이면 있다 → robot = "fr5"
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path

# 경로 밖으로 나가지 못하게 실행 이름은 이 모양만 받는다
RUN_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")


class RunNotFound(LookupError):
    pass


def _robot(run_dir: Path, summary: dict) -> str:
    if (run_dir / "fr5_log").is_dir() or summary.get("robot") == "fr5":
        return "fr5"
    return "limo"


def _top_cause(analysis: dict) -> dict | None:
    best = None
    for finding in analysis.get("findings", []):
        for cause in finding.get("likely_causes", []):
            conf = cause.get("confidence") if isinstance(cause.get("confidence"), (int, float)) else -1
            if best is None or conf > best["confidence"]:
                best = {"cause_code": cause.get("cause_code"), "confidence": conf}
    return best


def _load(run_dir: Path) -> dict:
    path = run_dir / "results" / "analysis.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    return {"summary": data.get("summary", {}), "analysis": data.get("analysis", {}),
            "analyzed_at": datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat()}


def _item(run_dir: Path, data: dict) -> dict:
    summary, analysis = data["summary"], data["analysis"]
    outcome = summary.get("outcome") if isinstance(summary.get("outcome"), dict) else {}
    return {
        "name": run_dir.name,
        "robot": _robot(run_dir, summary),
        "task": summary.get("task"),
        "scenario": summary.get("scenario"),
        "outcome": outcome.get("status"),
        "items_placed": outcome.get("items_placed"),
        "items_planned": outcome.get("items_planned"),
        "stopped_by": outcome.get("stopped_by"),
        "source": analysis.get("source"),
        "escalated": bool(analysis.get("escalated")),
        "top_cause": _top_cause(analysis),
        "has_fix": (run_dir / "results" / "fix.md").is_file(),
        "analyzed_at": data["analyzed_at"],
    }


def list_runs(runs_dir: Path) -> list[dict]:
    """분석 결과가 있는 실행 목록 (최근 분석 순). 읽다 깨진 파일은 건너뛴다."""
    items = []
    if not runs_dir.is_dir():
        return items
    for run_dir in runs_dir.iterdir():
        if not (run_dir / "results" / "analysis.json").is_file() or not RUN_NAME_RE.match(run_dir.name):
            continue
        try:
            items.append(_item(run_dir, _load(run_dir)))
        except (OSError, ValueError):
            continue
    return sorted(items, key=lambda i: i["analyzed_at"], reverse=True)


def get_run(runs_dir: Path, name: str) -> dict:
    if not RUN_NAME_RE.match(name):
        raise RunNotFound(name)
    run_dir = runs_dir / name
    if not (run_dir / "results" / "analysis.json").is_file():
        raise RunNotFound(name)
    try:
        data = _load(run_dir)
    except (OSError, ValueError) as exc:
        raise RunNotFound(f"{name}: {exc}") from exc
    fix = run_dir / "results" / "fix.md"
    return {**_item(run_dir, data), "summary": data["summary"], "analysis": data["analysis"],
            "fix_md": fix.read_text(encoding="utf-8") if fix.is_file() else None}
