"""저장된 실행 읽기 (대시보드 LLM 분석 화면용). 읽기만 하고 아무것도 쓰지 않는다.

이 중 하나라도 있으면 실행으로 보여준다 (분석 전이어도 프롬프트와 상태를 볼 수 있게):
    results/analysis.json   분석 결과 (analysis.analyze)
    results/status.json     자동 분석 상태 (analysis.auto_analyze): prompt_ready | pending | analyzing | done | failed | stale
    prompts/cause_prompt.txt  LLM 에 보내는 (또는 보낸) 프롬프트
그 밖에
    results/summary.json    요약 (분석 결과가 없을 때 쓴다)
    results/fix.md          코드 수정 기록 (analysis/fix.py, 있으면)
    evidence/*.jpg, evidence/evidence.json   증거 사진과 설명 (analysis/evidence.py)
    fr5_log/                FR5 실행이면 있다 → robot = "fr5"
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


def _mtime(path: Path) -> str | None:
    return datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat() if path.is_file() else None


def _json(path: Path):
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def _is_run(run_dir: Path) -> bool:
    return RUN_NAME_RE.match(run_dir.name) is not None and any(
        (run_dir / p).is_file() for p in ("results/analysis.json", "results/status.json", "prompts/cause_prompt.txt"))


def _load(run_dir: Path) -> dict:
    res = run_dir / "results"
    data = _json(res / "analysis.json") or {}
    summary = data.get("summary") or _json(res / "summary.json") or {}
    status = _json(res / "status.json") or {}
    analysis = data.get("analysis") or None
    times = [t for t in (_mtime(res / "analysis.json"), _mtime(res / "status.json"),
                         _mtime(run_dir / "prompts" / "cause_prompt.txt")) if t]
    return {"summary": summary, "analysis": analysis, "status": status,
            "analyzed_at": _mtime(res / "analysis.json"), "updated_at": max(times) if times else None}


def _state(data: dict) -> str:
    """상태 파일이 없는 예전 실행: 분석 결과가 있으면 done, 없으면 prompt_ready."""
    return data["status"].get("state") or ("done" if data["analysis"] else "prompt_ready")


def _evidence(run_dir: Path) -> list[dict]:
    d = run_dir / "evidence"
    captions = {e.get("file"): e.get("caption", "") for e in (_json(d / "evidence.json") or []) if isinstance(e, dict)}
    return [{"file": p.name, "caption": captions.get(p.name, "")} for p in sorted(d.glob("*.jpg"))] if d.is_dir() else []


def _item(run_dir: Path, data: dict) -> dict:
    summary, analysis, status = data["summary"], data["analysis"] or {}, data["status"]
    outcome = summary.get("outcome") if isinstance(summary.get("outcome"), dict) else {}
    review = analysis.get("needs_review") if data["analysis"] else None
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
        "updated_at": data["updated_at"],
        "state": _state(data),
        "state_reason": status.get("reason"),
        "needs_review": bool(review if review is not None else status.get("needs_review")),
        "review_reason": analysis.get("review_reason"),
        "has_prompt": (run_dir / "prompts" / "cause_prompt.txt").is_file(),
        "evidence_count": len(_evidence(run_dir)),
    }


def list_runs(runs_dir: Path) -> list[dict]:
    """실행 목록 (최근에 바뀐 순). 분석 전(프롬프트만 있거나 분석 대기)인 실행도 넣는다. 읽다 깨진 파일은 건너뛴다."""
    items = []
    if not runs_dir.is_dir():
        return items
    for run_dir in runs_dir.iterdir():
        if not run_dir.is_dir() or not _is_run(run_dir):
            continue
        try:
            items.append(_item(run_dir, _load(run_dir)))
        except (OSError, ValueError):
            continue
    return sorted(items, key=lambda i: i["updated_at"] or "", reverse=True)


EVIDENCE_FILE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\.jpe?g$")


def evidence_file(runs_dir: Path, name: str, file: str) -> Path:
    """runs/<실행>/evidence/<사진>.jpg 경로. 이름 모양이 다르거나 없거나 폴더 밖이면 RunNotFound."""
    if not RUN_NAME_RE.match(name) or not EVIDENCE_FILE_RE.match(file):
        raise RunNotFound(f"{name}/{file}")
    base = (runs_dir / name / "evidence").resolve()
    path = (base / file).resolve()
    if path.parent != base or not path.is_file():
        raise RunNotFound(f"{name}/{file}")
    return path


def get_run(runs_dir: Path, name: str) -> dict:
    if not RUN_NAME_RE.match(name):
        raise RunNotFound(name)
    run_dir = runs_dir / name
    if not _is_run(run_dir):
        raise RunNotFound(name)
    try:
        data = _load(run_dir)
    except (OSError, ValueError) as exc:
        raise RunNotFound(f"{name}: {exc}") from exc
    fix = run_dir / "results" / "fix.md"
    prompt = run_dir / "prompts" / "cause_prompt.txt"
    return {**_item(run_dir, data), "summary": data["summary"], "analysis": data["analysis"], "status": data["status"],
            "prompt": prompt.read_text(encoding="utf-8") if prompt.is_file() else None,
            "evidence": _evidence(run_dir),
            "fix_md": fix.read_text(encoding="utf-8") if fix.is_file() else None}
