"""FR5 실행 로그를 시작·메모·종료한다. 시작과 종료 사이에 실행한 FR5 도구는 모두 같은 실행 폴더에 기록한다.

실행 폴더: runs/<날짜_시각>_<호스트>_<작업>/fr5_log/ (runs/ 는 git 에 올리지 않는다. GLR_RUNS_DIR 로 바꿀 수 있다)
    meta.json      여기서 만든다 (started_epoch 가 모든 기록의 시간 기준이다)
    events.jsonl   C++ 도구(MotionController·GripperController)가 이동·그리퍼마다 한 줄. 여기서는 task_start·note·task_end
    samples.jsonl  C++ 도구가 이동·그리퍼 동작 중 약 10 Hz 로 남긴다
지금 실행 중인 폴더 이름은 runs/.fr5_current 에 적는다. 도구는 이 파일이 있을 때만 기록한다.

단계 이름은 도구를 부를 때 환경 변수로 넘긴다 (없으면 move / gripper):
    GLR_STEP=grasp GLR_ITEM=lemon ros/manipulator/build/tray_pick_tool grasp ...
    GLR_STEP=place GLR_ITEM=lemon GLR_SLOT=3 ros/manipulator/build/nudge_tool to ...

사용법:
    python3 -m analysis.fr5_run start kitting              # 실행 시작
    python3 -m analysis.fr5_run note "레몬 무늬면이 정면" --item lemon   # 사람이 본 것을 남긴다
    python3 -m analysis.fr5_run note "벽 충돌 경로였음" --cause PATH_COLLISION --corrects EXTERNAL_CONTROL  # 앞 메모 정정
    python3 -m analysis.fr5_run note "민무늬 면을 잡으려 해서 멈춤" --kind estop_reason --run 20261129_114811_lyn-dual_kitting  # 끝난 실행
    python3 -m analysis.fr5_run end done                   # 끝 (done: 계획대로 끝남). 닫으면 프롬프트 자동 생성,
                                                           # AI 서버가 켜져 있으면 분석까지 (analysis/auto_analyze.py)
    python3 -m analysis.fr5_run end fail --cause GRASP_EMPTY --reason "키위를 두 번 놓침"
    python3 -m analysis.fr5_run status                     # 지금 실행 중인 폴더
그 뒤 분석: python3 analysis/analyze.py runs/<실행 폴더>
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import socket
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCHEMA = "fr5_log/1"
# 로그 내용 판. 2: samples.gripper_state 를 바로잡음(1 도착, 2 물체 잡음) + gripper_raw 추가.
LOG_VERSION = 2
CURRENT = ".fr5_current"
TASKS = ("kitting", "packing", "skewer")


def runs_dir() -> Path:
    return Path(os.environ.get("GLR_RUNS_DIR") or REPO / "runs")


def current_run() -> Path | None:
    p = runs_dir() / CURRENT
    if not p.exists():
        return None
    name = p.read_text(encoding="utf-8").strip()
    return runs_dir() / name if name else None


def _git_commit() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=REPO, capture_output=True,
                              text=True, timeout=5).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def _started_epoch(run: Path) -> float:
    return float(json.loads((run / "fr5_log" / "meta.json").read_text(encoding="utf-8"))["started_epoch"])


def _append(run: Path, filename: str, row: dict) -> None:
    """한 줄을 한 번의 write 로 붙여 쓴다 (C++ 도구와 같은 파일에 써도 줄이 섞이지 않는다)."""
    line = json.dumps(row, ensure_ascii=False, default=_jsonable) + "\n"
    fd = os.open(run / "fr5_log" / filename, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
    try:
        os.write(fd, line.encode("utf-8"))
    finally:
        os.close(fd)


def _jsonable(v):
    """numpy 값 등 json 이 모르는 값을 바꾼다 (numpy 를 들이지 않으려고 tolist/item 만 본다)."""
    for attr in ("tolist", "item"):
        if hasattr(v, attr):
            return getattr(v, attr)()
    return str(v)


def append_event(run: Path, step: str, tool: str = "fr5_run", **fields) -> dict:
    row = {"t": round(time.time() - _started_epoch(run), 3), "tool": tool, "step": step}
    row.update({k: v for k, v in fields.items() if v is not None})
    _append(run, "events.jsonl", row)
    return row


# ---- 다른 Python 코드(ros/vision/kitting 등)가 쓰는 기록 함수. 실행 중이 아니면 아무것도 하지 않는다. ----

def log_event(step: str, tool: str, **fields) -> None:
    run = current_run()
    if run is not None:
        append_event(run, step, tool=tool, **fields)


def log_vision(kind: str, tool: str, result, score=None, latency_s=None, cause_code=None, detail=None, **extra) -> None:
    """vision.jsonl 한 줄: 카메라 인식 결과 (kind: tray_scan, tray_look, orient 등)."""
    run = current_run()
    if run is None:
        return
    row = {"t": round(time.time() - _started_epoch(run), 3), "tool": tool, "kind": kind, "result": result,
           "score": score, "latency_s": None if latency_s is None else round(latency_s, 3),
           "cause_code": cause_code, "detail": detail}
    row.update(extra)
    _append(run, "vision.jsonl", {k: v for k, v in row.items() if v is not None})


def step_env(step: str | None = None, item: str | None = None, slot: int | None = None,
             attempt: int | None = None) -> dict:
    """C++ 도구에 넘길 환경 변수 (GLR_STEP 등). 지금 환경에 더해 subprocess 의 env 로 쓴다."""
    env = dict(os.environ)
    for key, val in (("GLR_STEP", step), ("GLR_ITEM", item), ("GLR_SLOT", slot), ("GLR_ATTEMPT", attempt)):
        if val is None:
            env.pop(key, None)
        else:
            env[key] = str(val)
    return env


def start(task: str, scenario: str, note: str | None, force: bool, auto: bool = False) -> Path:
    cur = current_run()
    if cur is not None and not force:
        raise SystemExit(f"이미 실행 중입니다: {cur.name}\n  끝내려면: python3 -m analysis.fr5_run end done|fail"
                         "\n  버리고 새로 시작하려면 --force")
    now = time.time()
    host = re.sub(r"[^A-Za-z0-9-]", "-", socket.gethostname())[:24] or "host"
    name = f"{dt.datetime.fromtimestamp(now):%Y%m%d_%H%M%S}_{host}_{task}"
    run = runs_dir() / name
    (run / "fr5_log").mkdir(parents=True, exist_ok=False)
    meta = {
        "schema": SCHEMA,
        "log_version": LOG_VERSION,
        "run_id": name,
        "task": task,
        "scenario": scenario,
        "host": host,
        "git_commit": _git_commit(),
        "started_at": dt.datetime.fromtimestamp(now).astimezone().isoformat(timespec="seconds"),
        "started_epoch": round(now, 3),
        "tool": "fr5_tools",
        "source": "real",
    }
    if auto:   # 프로그램(run_kitting)이 도구를 불렀다 → nudge_tool 이동도 사람 보정이 아니다 (요약기가 본다)
        meta["auto"] = True
    (run / "fr5_log" / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    append_event(run, "task_start", task=task, detail={"note": note} if note else None)
    (runs_dir() / CURRENT).write_text(name + "\n", encoding="utf-8")
    return run


def find_run(name: str) -> Path:
    """실행 폴더 이름(runs/ 아래) 또는 경로 → 폴더. fr5_log/meta.json 이 있어야 한다."""
    p = Path(name)
    for cand in (p, runs_dir() / p.name):
        if (cand / "fr5_log" / "meta.json").is_file():
            return cand
    raise SystemExit(f"실행 폴더를 찾지 못했습니다: {name}")


def end(status: str, cause: str | None, reason: str | None) -> Path:
    run = current_run()
    if run is None:
        raise SystemExit("실행 중인 기록이 없습니다.")
    detail = {"status": status}
    if reason:
        detail["reason"] = reason
    append_event(run, "task_end", result="ok" if status == "done" else "fail", cause_code=cause, detail=detail)
    (runs_dir() / CURRENT).unlink(missing_ok=True)
    return run


def _auto(run: Path, action, skip: bool = False) -> None:
    """자동 프롬프트·분석 (analysis/auto_analyze.py). 실패해도 기록 명령은 정상으로 끝난다."""
    try:
        from analysis import auto_analyze as A
        if skip or not A.enabled():
            print("  자동 분석 꺼짐. 분석: python3 -m analysis.auto_analyze " + str(run))
            return
        st = action(A, run)
        label = {"prompt_ready": "프롬프트 만듦", "pending": "프롬프트 만듦, 분석 대기", "analyzing": "프롬프트 만듦, 분석 시작",
                 "stale": "프롬프트 다시 만듦, 다시 분석 필요", "failed": "실패", "done": "분석 완료"}.get(st.get("state"), st.get("state"))
        print(f"  자동 분석: {label}" + (f" — {st['reason']}" if st.get("reason") else ""))
    except Exception as exc:  # noqa: BLE001
        print(f"  자동 분석을 하지 못했습니다: {type(exc).__name__}: {exc}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("start", help="실행 시작")
    s.add_argument("task", choices=TASKS)
    s.add_argument("--scenario", default="S2/fr5")
    s.add_argument("--note", help="시작할 때 남길 메모 (박스 위치, 재료 배치 등)")
    s.add_argument("--force", action="store_true", help="끝내지 않은 실행이 있어도 새로 시작한다 (예전 것은 그대로 남는다)")
    s.add_argument("--auto", action="store_true", help="프로그램이 도구를 부르는 자동 실행 (run_kitting). 사람이 직접 실행하면 붙이지 않는다")
    n = sub.add_parser("note", help="사람이 본 것을 남긴다")
    n.add_argument("text")
    n.add_argument("--item")
    n.add_argument("--slot", type=int)
    n.add_argument("--fail", action="store_true", help="실패로 본 것이면 붙인다 (분석에서 실패로 센다)")
    n.add_argument("--cause", help="실패 원인 코드를 안다면 (예: WRONG_ORIENTATION)")
    n.add_argument("--corrects", metavar="CODE", help="앞 메모가 틀렸을 때 그 메모의 원인 코드 (분석에서 앞 메모를 뺀다)")
    n.add_argument("--run", help="이미 끝난 실행 폴더(이름 또는 경로)에 남긴다. 없으면 지금 실행 중인 것")
    n.add_argument("--kind", help="메모 종류 (예: estop_reason = 비상정지를 누른 이유)")
    e = sub.add_parser("end", help="실행 종료")
    e.add_argument("status", choices=("done", "fail", "aborted"))
    e.add_argument("--cause", help="멈춘 원인 코드 (예: GRASP_EMPTY)")
    e.add_argument("--reason", help="사람이 본 이유 한 줄")
    e.add_argument("--no-analyze", action="store_true",
                   help="닫은 뒤 프롬프트 자동 생성·분석을 하지 않는다 (환경 변수 GLR_AUTO_ANALYZE=0 과 같다)")
    sub.add_parser("status", help="지금 실행 중인 폴더")
    a = ap.parse_args(argv)

    if a.cmd == "start":
        run = start(a.task, a.scenario, a.note, a.force, a.auto)
        print(f"기록 시작: {run}")
        print("  이제 FR5 도구를 실행하면 이 폴더에 기록됩니다. 끝나면: python3 -m analysis.fr5_run end done|fail")
    elif a.cmd == "note":
        run = find_run(a.run) if a.run else current_run()
        if run is None:
            raise SystemExit("실행 중인 기록이 없습니다. 먼저 start 하거나 --run 으로 실행 폴더를 알려 주세요.")
        append_event(run, "note", item=a.item, slot=a.slot, result="fail" if a.fail else None,
                     cause_code=a.cause, detail={"text": a.text, "by": "human",
                                                 **({"corrects": a.corrects} if a.corrects else {}),
                                                 **({"kind": a.kind} if a.kind else {})})
        print(f"메모를 남겼습니다: {run.name}")
        if a.run:    # 끝난 실행: 프롬프트를 다시 만들고, 이미 분석했으면 다시 분석이 필요하다고 표시
            _auto(run, lambda m, r: m.on_note_added(r))
    elif a.cmd == "end":
        run = end(a.status, a.cause, a.reason)
        print(f"기록 종료: {run}")
        _auto(run, lambda m, r: m.on_run_end(r), skip=a.no_analyze)
    else:
        run = current_run()
        print(run if run else "실행 중인 기록이 없습니다.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
