"""저장된 실행 읽기 (대시보드 LLM 분석 화면용). 쓰는 것은 사람 메모(add_note)와 대화 기록(append_chat)뿐이다.

이 중 하나라도 있으면 실행으로 보여준다 (분석 전이어도 프롬프트와 상태를 볼 수 있게):
    results/analysis.json   분석 결과 (analysis.analyze)
    results/status.json     자동 분석 상태 (analysis.auto_analyze): prompt_ready | pending | analyzing | done | failed | stale
    prompts/cause_prompt.txt  LLM 에 보내는 (또는 보낸) 프롬프트
그 밖에
    results/summary.json    요약 (분석 결과가 없을 때 쓴다)
    results/fix.md          코드 수정 기록 (analysis/fix.py, 있으면)
    evidence/*.jpg, evidence/evidence.json   증거 사진과 설명 (analysis/evidence.py)
    results/chat.jsonl      대시보드에서 오간 질문·답변 (한 줄에 하나). 쓰는 곳은 append_chat 하나뿐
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
    # 요약: 분석 뒤에 사람 메모를 더하면 results/summary.json 만 새로 만들어진다 (analysis.auto_analyze.prepare).
    # 그래서 더 최근 것을 쓴다 (2026-11-29: 대시보드에서 메모를 남겼는데 분석 당시 요약이 보여 새 메모가 안 보였다).
    summary_file = res / "summary.json"
    newer = summary_file.is_file() and (not (res / "analysis.json").is_file()
                                        or summary_file.stat().st_mtime >= (res / "analysis.json").stat().st_mtime)
    summary = (_json(summary_file) if newer else None) or data.get("summary") or _json(summary_file) or {}
    status = _json(res / "status.json") or {}
    analysis = data.get("analysis") or None
    times = [t for t in (_mtime(res / "analysis.json"), _mtime(res / "status.json"),
                         _mtime(run_dir / "prompts" / "cause_prompt.txt"),
                         _mtime(res / "chat.jsonl")) if t]   # 대화도 최근 변경 (2026-11-29: 질문한 실행이 목록 위로 오게)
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


class RunBusy(RuntimeError):
    pass


ANALYZING_STALE_S = 900   # 이보다 오래 analyzing 이면 작업이 죽은 것으로 보고 다시 시작을 허락한다


def start_analysis(runs_dir: Path, name: str, *, claude: bool, python: str, repo_root: Path, self_url: str) -> dict:
    """백그라운드로 다시 분석한다 (analysis.auto_analyze --worker. fr5_run end 자동 분석과 같은 작업).
    로그를 다시 읽어 요약·프롬프트·증거 사진을 새로 만든 뒤 이 AI 서버의 /analyze 로 보낸다.
    지금은 FR5 실행만 (LIMO rosbag 은 터미널의 analysis.analyze)."""
    import subprocess
    import time

    if not RUN_NAME_RE.match(name) or not _is_run(runs_dir / name):
        raise RunNotFound(name)
    run_dir = (runs_dir / name).resolve()
    if not (run_dir / "fr5_log" / "meta.json").is_file():
        raise ValueError("FR5 실행만 대시보드에서 다시 분석할 수 있습니다 (LIMO 는 터미널: python3 -m analysis.analyze)")
    status_path = run_dir / "results" / "status.json"
    status = _json(status_path) or {}
    if status.get("state") == "analyzing" and time.time() - status_path.stat().st_mtime < ANALYZING_STALE_S:
        raise RunBusy("이미 분석 중입니다")
    status_path.parent.mkdir(parents=True, exist_ok=True)
    new = {"state": "analyzing", "updated": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
           "prompt": "prompts/cause_prompt.txt", "requested": "claude" if claude else "auto", "by": "dashboard"}
    status_path.write_text(json.dumps(new, ensure_ascii=False, indent=1), encoding="utf-8")
    # 분석 전용 venv 로 돈다 (python 인자). ROS 경로는 빼서 venv 라이브러리를 가리지 않게 한다.
    env = {k: v for k, v in __import__("os").environ.items() if k not in ("PYTHONPATH", "AMENT_PREFIX_PATH")}
    env["GLR_AI_URL"] = self_url
    log = open(run_dir / "results" / "auto_analyze.log", "a", encoding="utf-8")
    subprocess.Popen([python, "-m", "analysis.auto_analyze", str(run_dir), "--worker", *(["--claude"] if claude else [])],
                     cwd=repo_root, env=env, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                     start_new_session=True)
    return new


def add_note(runs_dir: Path, name: str, *, text: str, kind: str, item: str | None, python: str,
             repo_root: Path) -> dict:
    """끝난 실행에 사람 메모를 남긴다. fr5_run note --run 을 분석 venv 로 실행한다 (터미널에서 남기는 것과 같은 기록):
    fr5_log/events.jsonl 에 note 한 줄 → 프롬프트를 다시 만들고, 이미 분석했으면 상태를 stale(다시 분석 필요)로."""
    import os
    import subprocess

    if not RUN_NAME_RE.match(name) or not _is_run(runs_dir / name):
        raise RunNotFound(name)
    if not (runs_dir / name / "fr5_log" / "meta.json").is_file():
        raise ValueError("FR5 실행에만 메모를 남길 수 있습니다")
    clean = " ".join(text.split())   # 줄바꿈·연속 공백을 한 칸으로 (로그 한 줄)
    cmd = [python, "-m", "analysis.fr5_run", "note", clean, "--run", name, "--kind", kind]
    if kind == "estop_reason":
        cmd.append("--fail")
    if item:
        cmd += ["--item", item]
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "AMENT_PREFIX_PATH")}
    env["GLR_RUNS_DIR"] = str(runs_dir.resolve())
    r = subprocess.run(cmd, cwd=repo_root, env=env, capture_output=True, text=True, timeout=60)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout).strip()[-300:] or f"종료 코드 {r.returncode}")
    return {"ok": True, "output": r.stdout.strip(), "status": _json(runs_dir / name / "results" / "status.json") or {}}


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


CHAT_FILE = "chat.jsonl"
CHAT_MAX_LINES = 500          # 읽을 때 최근 것만 (대화가 아주 길어도 응답이 커지지 않게)


def _chat(run_dir: Path) -> list[dict]:
    f = run_dir / "results" / CHAT_FILE
    if not f.is_file():
        return []
    out = []
    for line in f.read_text(encoding="utf-8").splitlines()[-CHAT_MAX_LINES:]:
        try:
            row = json.loads(line)
        except ValueError:
            continue          # 반쯤 쓴 줄 등은 건너뛴다
        if isinstance(row, dict) and row.get("who") in ("user", "ollama", "claude") and isinstance(row.get("text"), str):
            out.append(row)
    return out


def append_chat(runs_dir: Path, name: str, turn: dict) -> dict:
    """대시보드 대화 한 줄을 results/chat.jsonl 에 더한다 (새로고침해도 대화가 남게). 시각이 없으면 지금."""
    if not RUN_NAME_RE.match(name):
        raise RunNotFound(name)
    run_dir = runs_dir / name
    if not _is_run(run_dir):
        raise RunNotFound(name)
    row = {k: v for k, v in turn.items() if v is not None}
    row.setdefault("at", datetime.now(timezone.utc).isoformat(timespec="seconds"))
    (run_dir / "results").mkdir(exist_ok=True)
    with open(run_dir / "results" / CHAT_FILE, "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    return row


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
            "chat": _chat(run_dir),
            "fix_md": fix.read_text(encoding="utf-8") if fix.is_file() else None}
