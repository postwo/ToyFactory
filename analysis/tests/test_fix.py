"""AI 코드 수정 흐름 시험. 진짜 Claude 대신 가짜 수정 함수를 쓰고, 임시 git 저장소에서 돈다.

    python3 -m pytest analysis/tests
"""
import subprocess

import pytest

from analysis.fix import PARAMS_FILE, build_claude_args, fixable_causes, outside_allowed, run_fix

DROP = {"status": "중단", "findings": [{"anomaly": "파인애플 운반 중 놓침", "likely_causes": [
    {"cause_code": "GRIP_TOO_SHALLOW", "explanation": "5 mm 로 얕게 잡음", "confidence": 0.8},
    {"cause_code": "CARRY_SPEED_HIGH", "explanation": "60 % 로 빠름", "confidence": 0.6}]}]}
NORMAL = {"status": "정상", "findings": [{"anomaly": "이상 없음", "likely_causes": [
    {"cause_code": "NONE", "explanation": "", "confidence": 1.0}]}]}
HARDWARE = {"status": "중단", "findings": [{"anomaly": "컨트롤러 멈춤", "likely_causes": [
    {"cause_code": "FR5_CONTROLLER_ERROR", "explanation": "", "confidence": 0.9}]}]}


def git(*args, cwd):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    (root / "ros/manipulator/config").mkdir(parents=True)
    (root / PARAMS_FILE).write_text("pineapple:\n  depth_mm: 5\n")
    git("init", "-q", cwd=root)
    git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "init", "--allow-empty", cwd=root)
    git("add", "-A", cwd=root)
    git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "params", cwd=root)
    return root


def answers(*replies):
    it = iter(replies)
    return lambda _q: next(it)


def fake_claude(edit_path=PARAMS_FILE, text="pineapple:\n  depth_mm: 10\n"):
    calls = []

    def runner(prompt, cwd):
        calls.append(prompt)
        if edit_path:
            path = cwd / edit_path
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        return {"result": "파인애플 깊이 5→10"}
    runner.calls = calls
    return runner


def test_fixable_causes_skip_none_and_hardware():
    assert [c["cause_code"] for c in fixable_causes(DROP)] == ["GRIP_TOO_SHALLOW", "CARRY_SPEED_HIGH"]
    assert fixable_causes(NORMAL) == []
    assert fixable_causes(HARDWARE) == []


def test_claude_args_limit_edits_to_allowed_dirs():
    args = build_claude_args()
    allowed = args[args.index("--allowedTools") + 1]
    assert "Edit(./ros/manipulator/**)" in allowed and "Bash(python3 -m pytest:*)" in allowed
    assert "Edit," not in allowed + ","  # 경로 없는 Edit 는 허용하지 않는다
    assert outside_allowed(["ros/manipulator/a.yaml", "server/x.py"]) == ["server/x.py"]


def test_no_question_without_fixable_cause(repo, tmp_path):
    runner = fake_claude()
    assert run_fix(tmp_path / "run", {}, NORMAL, ask=answers(), claude_runner=runner, repo_root=repo) == "no_cause"
    assert runner.calls == []


def test_declined_calls_claude_zero_times(repo, tmp_path):
    runner = fake_claude()
    out = run_fix(tmp_path / "run", {}, DROP, ask=answers("n"), claude_runner=runner, repo_root=repo)
    assert out == "declined" and runner.calls == []


def test_accept_then_apply(repo, tmp_path):
    runner = fake_claude()
    out = run_fix(tmp_path / "run", {"run": "x"}, DROP, ask=answers("y", "y"), claude_runner=runner,
                  repo_root=repo, test_cmd=None)
    assert out == "applied" and len(runner.calls) == 1
    assert "GRIP_TOO_SHALLOW" in runner.calls[0]
    assert (repo / PARAMS_FILE).read_text() == "pineapple:\n  depth_mm: 10\n"   # 커밋 없이 적용
    assert "ai-fix/" not in git("branch", cwd=repo)                              # worktree·브랜치 정리
    assert "applied" in (tmp_path / "run/results/fix.md").read_text()


def test_accept_then_discard_leaves_repo_untouched(repo, tmp_path):
    out = run_fix(tmp_path / "run", {}, DROP, ask=answers("y", "n"), claude_runner=fake_claude(),
                  repo_root=repo, test_cmd=None)
    assert out == "discarded"
    assert (repo / PARAMS_FILE).read_text() == "pineapple:\n  depth_mm: 5\n"
    assert git("status", "--porcelain", cwd=repo) == ""


def test_edit_outside_allowed_dirs_is_rejected(repo, tmp_path):
    out = run_fix(tmp_path / "run", {}, DROP, ask=answers("y"), claude_runner=fake_claude("server/x.py", "x"),
                  repo_root=repo, test_cmd=None)
    assert out == "rejected"
    assert not (repo / "server/x.py").exists()
