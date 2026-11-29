"""FR5 실행 기록을 닫을 때(fr5_run end) 프롬프트를 자동으로 만들고, AI 서버가 켜져 있으면 분석까지 한다.

    fr5_run end
     ├─ 1) 프롬프트 만들기 (그 자리에서, 몇 초): 요약 → 프롬프트 → 증거 사진
     │     runs/<실행>/prompts/cause_prompt.txt, results/summary.json, evidence/*.jpg
     └─ 2) AI 서버 /health 확인 (2 초)
           켜져 있음 → 분석을 백그라운드 프로세스로 (analysis.analyze 와 같은 흐름. Claude Code 넘김도 평소 규칙대로)
           꺼져 있음 → "분석 대기(pending)" 로 남긴다. 분석은 나중에 대시보드 버튼이나 analyze 명령으로 한다.

상태는 runs/<실행>/results/status.json 에 남긴다 (대시보드가 읽는다):
    prompt_ready  프롬프트만 만들었다 (분석은 아직)
    pending       AI 서버가 꺼져 있거나 토큰이 없어 분석하지 않았다 (reason 에 이유)
    analyzing     백그라운드 분석 중
    done          분석 결과가 있다 (results/analysis.json)
    failed        프롬프트나 분석에 실패했다 (reason)
    stale         분석 뒤에 사람 메모가 추가되었다 → 프롬프트는 새로 만들었고 다시 분석이 필요하다

프롬프트나 분석이 실패해도 fr5_run end 는 정상으로 끝난다 (실행 로그가 닫히지 않는 일이 없게).
끄기: fr5_run end ... --no-analyze 또는 환경 변수 GLR_AUTO_ANALYZE=0

직접 실행:
    python3 -m analysis.auto_analyze runs/<실행>                # 프롬프트 + (AI 서버가 켜져 있으면) 분석
    python3 -m analysis.auto_analyze runs/<실행> --prompt-only  # 프롬프트만
LIMO(rosbag) 실행은 아직 하지 않는다 (나중에 같은 방식으로).
"""
from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
STATUS_FILE = "status.json"


def enabled() -> bool:
    return os.environ.get("GLR_AUTO_ANALYZE", "1") not in ("0", "false", "no")


def read_status(run_dir: Path) -> dict:
    f = Path(run_dir) / "results" / STATUS_FILE
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def write_status(run_dir: Path, state: str, reason: str | None = None, **extra) -> dict:
    results = Path(run_dir) / "results"
    results.mkdir(parents=True, exist_ok=True)
    data = {"state": state, "updated": dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "prompt": "prompts/cause_prompt.txt"}
    if reason:
        data["reason"] = reason
    data.update(extra)
    tmp = results / (STATUS_FILE + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(results / STATUS_FILE)      # 대시보드가 반쯤 쓴 파일을 읽지 않게
    return data


def prepare(run_dir: Path) -> dict:
    """요약·프롬프트·증거 사진을 만든다 (AI 서버 없이). 만든 것의 요약을 돌려준다."""
    from analysis.evidence import collect, stop_point
    from analysis.fr5_reader import read_fr5_log
    from analysis.prompt import build_fr5_prompt
    from analysis.summarize_fr5 import summarize_fr5

    run_dir = Path(run_dir)
    log = read_fr5_log(run_dir)
    summary = summarize_fr5(log, run_dir.name)
    prompt = build_fr5_prompt(summary)
    step, item = stop_point(summary)
    evidence = collect(run_dir, log.vision, item, step)
    (run_dir / "prompts").mkdir(parents=True, exist_ok=True)
    (run_dir / "prompts" / "cause_prompt.txt").write_text(prompt, encoding="utf-8")
    (run_dir / "results").mkdir(parents=True, exist_ok=True)
    (run_dir / "results" / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2),
                                                      encoding="utf-8")
    return {"prompt_chars": len(prompt), "evidence": len(evidence),
            "outcome": (summary.get("outcome") or {}).get("status")}


def server_ready(timeout_s: float = 2.0) -> str | None:
    """분석할 수 있으면 None, 아니면 이유."""
    import requests

    from analysis.ai_client import DEFAULT_URL

    if not os.environ.get("GLR_AI_TOKEN"):
        return "GLR_AI_TOKEN 환경 변수가 없음"
    url = os.environ.get("GLR_AI_URL", DEFAULT_URL).rstrip("/")
    try:
        r = requests.get(f"{url}/health", timeout=timeout_s)
        if r.status_code == 200 and r.json().get("status") == "ok":
            return None
        return f"AI 서버 상태 이상 ({url}/health → {r.status_code})"
    except (requests.RequestException, ValueError) as exc:
        return f"AI 서버 연결 안 됨 ({url}): {type(exc).__name__}"


def analysis_python() -> str:
    """분석 작업에 쓸 파이썬: GLR_ANALYSIS_PYTHON → 분석 전용 venv(analysis/.venv) → 지금 파이썬.
    fr5_run end 는 키팅(시스템·ROS 파이썬)에서 불리지만 분석은 대시보드 "다시 분석" 과 같은 venv 에서 돌린다."""
    env = os.environ.get("GLR_ANALYSIS_PYTHON")
    if env:
        return env
    venv = REPO / "analysis" / ".venv" / "bin" / "python"
    return str(venv) if venv.exists() else sys.executable


def worker_env() -> dict:
    """ROS 경로(PYTHONPATH 등)를 빼고 넘긴다. FR5 분석에는 ROS 가 필요 없고, 섞이면 venv 의 라이브러리를 가린다."""
    return {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "AMENT_PREFIX_PATH", "PYTHONNOUSERSITE")}


def start_background(run_dir: Path) -> None:
    """분석을 백그라운드 프로세스로. 이 프로세스(fr5_run end)는 기다리지 않는다."""
    log = open(Path(run_dir) / "results" / "auto_analyze.log", "a", encoding="utf-8")
    subprocess.Popen([analysis_python(), "-m", "analysis.auto_analyze", str(run_dir), "--worker"], cwd=REPO,
                     env=worker_env(), stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                     start_new_session=True)


def worker(run_dir: Path, force_claude: bool = False) -> int:
    """백그라운드 분석 본체: analysis.analyze 와 같은 흐름 (코드 수정 묻기 없음).
    force_claude: 사람이 대시보드에서 "Claude로 분석" 을 눌렀을 때 (Ollama 를 건너뜀)."""
    from analysis.analyze import analyze

    print(f"[작업] {dt.datetime.now():%Y-%m-%d %H:%M:%S} 파이썬 {sys.executable} (환경 {sys.prefix})"
          + (" · Claude 요청" if force_claude else ""), flush=True)
    write_status(run_dir, "analyzing", requested="claude" if force_claude else "auto")
    try:
        result = analyze(str(run_dir), offer_fix=False, force_claude=force_claude)
    except Exception as exc:  # noqa: BLE001  분석 실패는 상태로 남긴다
        write_status(run_dir, "failed", f"분석 중 오류: {type(exc).__name__}: {exc}")
        return 1
    if result.get("source") is None:      # AI 서버 응답이 없었다 (analyze 가 근거 부족 결과만 남김)
        write_status(run_dir, "failed", result.get("overall_assessment"))
        return 1
    write_status(run_dir, "done", source=result.get("source"), needs_review=bool(result.get("needs_review")))
    return 0


def on_run_end(run_dir: Path, analyze_too: bool = True) -> dict:
    """fr5_run end 가 부른다. 무슨 일이 있어도 예외를 밖으로 내지 않는다."""
    run_dir = Path(run_dir)
    try:
        info = prepare(run_dir)
    except Exception as exc:  # noqa: BLE001
        return write_status(run_dir, "failed", f"프롬프트를 만들지 못함: {type(exc).__name__}: {exc}")
    if not analyze_too:
        return write_status(run_dir, "prompt_ready", **info)
    why = server_ready()
    if why:
        return write_status(run_dir, "pending", why, **info)
    try:
        write_status(run_dir, "analyzing", **info)
        start_background(run_dir)
        return read_status(run_dir)
    except OSError as exc:
        return write_status(run_dir, "pending", f"백그라운드 분석을 시작하지 못함: {exc}", **info)


def on_note_added(run_dir: Path) -> dict:
    """끝난 실행에 사람 메모를 더했을 때: 프롬프트만 새로 만들고, 이미 분석했으면 stale 로 표시한다."""
    run_dir = Path(run_dir)
    before = read_status(run_dir).get("state")
    try:
        info = prepare(run_dir)
    except Exception as exc:  # noqa: BLE001
        return write_status(run_dir, "failed", f"프롬프트를 다시 만들지 못함: {type(exc).__name__}: {exc}")
    if before in ("done", "analyzing", "failed", "stale") or (run_dir / "results" / "analysis.json").exists():
        return write_status(run_dir, "stale", "분석 뒤에 사람 메모가 추가됨 — 다시 분석 필요", **info)
    return write_status(run_dir, before or "prompt_ready", read_status(run_dir).get("reason"), **info)


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0].startswith("--"):
        print(__doc__)
        return 2
    run_dir = Path(args[0])
    if "--worker" in args:
        return worker(run_dir, force_claude="--claude" in args)
    st = on_run_end(run_dir, analyze_too="--prompt-only" not in args)
    print(f"{run_dir.name}: {st['state']}" + (f" ({st['reason']})" if st.get("reason") else ""))
    return 0 if st["state"] != "failed" else 1


if __name__ == "__main__":
    sys.exit(main())
