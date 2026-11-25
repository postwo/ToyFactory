"""분석 결과로 코드를 고칠지 사용자에게 묻고, 수락하면 Claude Code 로 고친다 (FR5 키팅만).

흐름 (analysis.analyze 가 리포트를 저장한 뒤 부른다):
    1. 분석 결과의 원인 코드 중 코드로 고칠 수 있는 것(FIXABLE)만 고른다. 없으면 묻지 않는다.
       하드웨어·환경 원인(FR5_CONTROLLER_ERROR 등)은 분석 결과만 보여준다.
    2. "코드를 수정할까요? [y/N]" — 아니면 끝 (Claude 호출 0번).
    3. 수락하면 Claude Code 를 1번 부른다. 작업은 임시 git worktree(브랜치 ai-fix/<run>-<시각>)에서만 한다.
       현재 작업 폴더는 건드리지 않고, push 하지 않는다.
       Claude 가 쓸 수 있는 도구: Read, Grep, Glob, 허용 폴더 안의 Edit/Write, python3 -m pytest.
       로봇을 움직이는 도구 실행(--confirm-motion), git, 그 밖의 명령은 쓸 수 없다.
    4. 바뀐 파일·diff·시험 결과를 보여주고 "현재 작업 폴더에 반영할까요? [y/N]" 를 묻는다.
       반영하면 diff 를 현재 작업 폴더에 커밋 없이 적용한다 (커밋은 사용자가 한다). 그 뒤 worktree 를 지운다.

주의: worktree 는 HEAD 기준이라, 커밋 안 한 변경은 Claude 가 보지 못한다.
기록: runs/<run>/results/fix.md (Claude 설명 + diff + 시험 결과)
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Callable

REPO_ROOT = Path(__file__).resolve().parent.parent

# 코드(설정값·로직)로 고칠 수 있는 원인 코드. 여기 없는 코드(하드웨어·환경, NONE, UNKNOWN)는 묻지 않는다.
FIXABLE = {
    "GRIP_TOO_SHALLOW": "잡는 깊이 (grip depth)",
    "CARRY_SPEED_HIGH": "운반 속도",
    "GRIPPER_FORCE_LOW": "그리퍼 힘 설정",
    "CAMERA_TOO_FAR": "카드 촬영 높이",
    "CARD_TOO_SMALL": "카드 촬영 높이",
    "VISION_LOW_CONFIDENCE": "인식 신뢰도 임계값·다시 인식",
    "VISION_POSE_ERROR": "인식 신뢰도 임계값·다시 인식",
}
# Claude 가 고칠 수 있는 폴더 (저장소 기준)
ALLOWED_DIRS = ("ros/manipulator/", "ros/vision/")
PARAMS_FILE = "ros/manipulator/config/kitting_params.yaml"
CLAUDE_TIMEOUT_S = 600
TEST_CMD = ["python3", "-m", "pytest", "-q", "analysis/tests"]
# ROS(humble) 의 launch_testing pytest 플러그인이 최신 pytest 와 충돌해서 끈다
TEST_ENV = {**os.environ, "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"}

SYSTEM_PROMPT = (
    "너는 FR5 로봇팔 키팅 코드를 고치는 도우미다. 로그 분석 결과로 원인을 고친다. "
    "가장 작은 변경을 하고, 설정값으로 고칠 수 있으면 설정 파일을 먼저 고친다. "
    "허용된 폴더 밖은 고치지 않는다. 로봇을 움직이는 프로그램은 실행하지 않는다. "
    "답은 한국어로 짧게 한다."
)


def fixable_causes(analysis: dict) -> list[dict]:
    """분석 결과에서 코드로 고칠 수 있는 원인만 확신도 높은 순으로 돌려준다 (코드별 한 번)."""
    found: dict[str, dict] = {}
    for finding in analysis.get("findings", []):
        for cause in finding.get("likely_causes", []):
            code = str(cause.get("cause_code", "")).upper()
            if code not in FIXABLE:
                continue
            conf = cause.get("confidence") if isinstance(cause.get("confidence"), (int, float)) else 0.0
            if code not in found or conf > found[code]["confidence"]:
                found[code] = {"cause_code": code, "confidence": conf,
                               "explanation": cause.get("explanation", ""),
                               "anomaly": finding.get("anomaly", ""), "target": FIXABLE[code]}
    return sorted(found.values(), key=lambda c: -c["confidence"])


def build_fix_prompt(run_name: str, summary: dict, analysis: dict, causes: list[dict]) -> str:
    findings = {k: analysis.get(k) for k in ("status", "overall_assessment", "findings", "recommended_checks")}
    lines = [
        f"FR5 키팅 실행 `{run_name}` 이 실패했다. 아래 분석 결과의 원인을 코드에서 고쳐라.",
        "",
        "## 고칠 원인 (분석 결과에서 코드로 고칠 수 있는 것만)",
    ]
    for c in causes:
        lines.append(f"- {c['cause_code']} (확신도 {c['confidence']:.2f}, 대상: {c['target']}): {c['explanation']}")
    lines += [
        "",
        "## 규칙",
        f"- 고칠 수 있는 폴더: {', '.join(ALLOWED_DIRS)} (다른 곳은 고치지 마라)",
        f"- 키팅 파라미터는 `{PARAMS_FILE}` 에 있다. 설정값으로 고칠 수 있으면 이 파일만 고친다.",
        "- 로그의 다른 정상 사례(다른 과일의 깊이·속도 등)를 근거로 값을 정한다. 근거 없는 값은 쓰지 마라.",
        "- 원인과 상관없는 정리·리팩터링은 하지 마라.",
        f"- 고친 뒤 `{' '.join(TEST_CMD)}` 로 시험할 수 있다. 로봇을 움직이는 프로그램은 실행하지 마라.",
        "- 마지막 답: 무엇을 왜 바꿨는지 3~5줄. 고칠 수 없다고 판단하면 아무것도 바꾸지 말고 이유를 적어라.",
        "",
        "## 분석 결과 (Ollama/Claude Code)",
        "```json",
        json.dumps(findings, ensure_ascii=False, indent=2),
        "```",
        "",
        "## 로그 요약",
        "```json",
        json.dumps(summary, ensure_ascii=False, indent=2),
        "```",
    ]
    return "\n".join(lines) + "\n"


def build_claude_args(command: str = "claude", model: str = "") -> list[str]:
    edit_rules = [f"{tool}(./{d}**)" for d in ALLOWED_DIRS for tool in ("Edit", "Write")]
    args = [
        command, "-p",
        "--tools", "Read,Grep,Glob,Edit,Write,Bash",
        # -p 에서는 허용 목록에 없는 도구 호출이 자동으로 거부된다
        "--allowedTools", ",".join(["Read", "Grep", "Glob", "Bash(python3 -m pytest:*)", *edit_rules]),
        "--disallowedTools", "Bash(git:*)",
        "--strict-mcp-config",
        "--setting-sources", "",
        "--disable-slash-commands",
        "--no-session-persistence",
        "--output-format", "json",
        "--append-system-prompt", SYSTEM_PROMPT,
    ]
    if model:
        args += ["--model", model]
    return args


def default_claude_runner(prompt: str, cwd: Path) -> dict:
    """claude -p 를 worktree 에서 돌리고 JSON 출력을 돌려준다."""
    if shutil.which("claude") is None:
        raise RuntimeError("claude 명령을 찾을 수 없음 (Claude Code 설치 필요)")
    proc = subprocess.run(build_claude_args(), input=prompt, capture_output=True, text=True,
                          timeout=CLAUDE_TIMEOUT_S, cwd=cwd, env=TEST_ENV)
    if proc.returncode != 0:
        raise RuntimeError(f"claude 종료 코드 {proc.returncode}: {(proc.stderr or proc.stdout)[-300:]}")
    return json.loads(proc.stdout)


def _git(*args: str, cwd: Path, check: bool = True, input: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=check, input=input)


def _ask(ask: Callable[[str], str], question: str) -> bool:
    try:
        return ask(f"{question} [y/N] ").strip().lower() in ("y", "yes", "ㅛ")
    except EOFError:
        return False


def outside_allowed(files: list[str]) -> list[str]:
    return [f for f in files if not f.startswith(ALLOWED_DIRS)]


def run_fix(run_dir: Path, summary: dict, analysis: dict, *,
            ask: Callable[[str], str] = input,
            claude_runner: Callable[[str, Path], dict] = default_claude_runner,
            repo_root: Path = REPO_ROOT,
            test_cmd: list[str] | None = TEST_CMD) -> str:
    """반환: 'no_cause' | 'declined' | 'no_change' | 'rejected' | 'applied' | 'discarded' | 'error'."""
    run_dir = Path(run_dir)
    causes = fixable_causes(analysis)
    if not causes:
        print("  코드로 고칠 원인이 없어 수정을 묻지 않음 (정상이거나 하드웨어·환경 원인)")
        return "no_cause"

    print("  코드로 고칠 수 있는 원인:")
    for c in causes:
        print(f"    - {c['cause_code']} ({c['confidence']:.2f}) → {c['target']}: {c['explanation']}")
    if not _ask(ask, "  코드를 수정할까요?"):
        print("  수정 안 함")
        return "declined"

    run_name = run_dir.name
    branch = f"ai-fix/{run_name}-{time.strftime('%Y%m%d_%H%M%S')}"
    wt = Path(tempfile.mkdtemp(prefix=f"glr_ai_fix_{run_name}_"))
    wt.rmdir()  # git worktree add 가 직접 만든다
    _git("worktree", "add", "-q", "-b", branch, str(wt), "HEAD", cwd=repo_root)
    print(f"  작업 위치: {wt} (브랜치 {branch})")
    keep = False
    try:
        print("  Claude Code 수정 중 (최대 10분)...")
        try:
            out = claude_runner(build_fix_prompt(run_name, summary, analysis, causes), wt)
        except (RuntimeError, subprocess.TimeoutExpired, json.JSONDecodeError) as exc:
            print(f"  Claude Code 실패: {exc}")
            return "error"
        explanation = str(out.get("result", "")).strip()
        print("\n  [Claude Code 설명]\n" + "\n".join("  " + ln for ln in explanation.splitlines()))

        _git("add", "-A", cwd=wt)
        files = [f for f in _git("diff", "--cached", "--name-only", cwd=wt).stdout.splitlines() if f]
        diff = _git("diff", "--cached", cwd=wt).stdout
        if not files:
            print("  바뀐 파일 없음")
            _write_record(run_dir, causes, explanation, "", None, "no_change")
            return "no_change"

        print(f"\n  [바뀐 파일] {', '.join(files)}\n")
        print(diff)
        bad = outside_allowed(files)
        if bad:
            print(f"  허용 폴더 밖을 고쳐서 반영하지 않음: {', '.join(bad)}")
            _write_record(run_dir, causes, explanation, diff, None, "rejected")
            return "rejected"

        test_out = None
        if test_cmd:
            proc = subprocess.run(test_cmd, cwd=wt, capture_output=True, text=True, env=TEST_ENV)
            test_out = f"종료 코드 {proc.returncode}\n{(proc.stdout + proc.stderr)[-2000:]}"
            print(f"  [시험 결과] {' '.join(test_cmd)}\n{test_out}")

        if _ask(ask, "  현재 작업 폴더에 반영할까요? (커밋은 하지 않음)"):
            applied = _git("apply", "-", cwd=repo_root, input=diff, check=False)
            if applied.returncode != 0:
                keep = True
                print(f"  반영 실패: {applied.stderr.strip()}\n  worktree 를 남겨 둠: {wt} (브랜치 {branch})")
                _write_record(run_dir, causes, explanation, diff, test_out, "error")
                return "error"
            print("  반영함. git diff 로 확인하고 직접 커밋하세요.")
            _write_record(run_dir, causes, explanation, diff, test_out, "applied")
            return "applied"
        print("  반영 안 함 (버림)")
        _write_record(run_dir, causes, explanation, diff, test_out, "discarded")
        return "discarded"
    finally:
        if not keep:
            _git("worktree", "remove", "--force", str(wt), cwd=repo_root, check=False)
            _git("branch", "-D", branch, cwd=repo_root, check=False)


def _write_record(run_dir: Path, causes: list[dict], explanation: str, diff: str,
                  test_out: str | None, outcome: str) -> None:
    results = run_dir / "results"
    results.mkdir(parents=True, exist_ok=True)
    lines = [f"# AI 코드 수정 기록: {run_dir.name}", "", f"- 결과: {outcome}",
             f"- 원인: {', '.join(c['cause_code'] for c in causes)}", "", "## Claude Code 설명", explanation or "(없음)"]
    if diff:
        lines += ["", "## diff", "```diff", diff.rstrip(), "```"]
    if test_out:
        lines += ["", "## 시험 결과", "```", test_out.rstrip(), "```"]
    (results / "fix.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
