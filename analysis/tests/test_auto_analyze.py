"""fr5_run end 때 자동 프롬프트·분석 (analysis/auto_analyze.py). AI 서버 없이 돈다.

    PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest analysis/tests
"""
import json

import pytest

from analysis import auto_analyze as A
from analysis import fr5_run
from analysis.tests.test_fr5_real import T0, _grape_flow, _write


@pytest.fixture
def run(tmp_path):
    r = tmp_path / "20261129_170000_host_kitting"
    events = [{"t": 0.0, "tool": "fr5_run", "step": "task_start", "task": "kitting"}, *_grape_flow(),
              {"t": 300.0, "tool": "fr5_run", "step": "task_end", "result": "ok", "detail": {"status": "done"}}]
    _write(r, {"schema": "fr5_log/1", "task": "kitting", "scenario": "S2/fr5", "source": "real", "started_epoch": T0},
           events)
    return r


def test_server_down_leaves_prompt_and_pending(run, monkeypatch):
    monkeypatch.setenv("GLR_AI_TOKEN", "t")
    monkeypatch.setenv("GLR_AI_URL", "http://127.0.0.1:9")      # 아무도 듣지 않는 포트
    st = A.on_run_end(run)
    assert st["state"] == "pending" and "연결 안 됨" in st["reason"]
    assert (run / "prompts" / "cause_prompt.txt").read_text().startswith("너는 FR5")
    assert json.loads((run / "results" / "summary.json").read_text())["robot"] == "fr5"
    assert A.read_status(run)["state"] == "pending"


def test_no_token_is_pending(run, monkeypatch):
    monkeypatch.delenv("GLR_AI_TOKEN", raising=False)
    assert A.on_run_end(run)["reason"] == "GLR_AI_TOKEN 환경 변수가 없음"


def test_server_up_starts_background_analysis(run, monkeypatch):
    started = []
    monkeypatch.setattr(A, "server_ready", lambda timeout_s=2.0: None)
    monkeypatch.setattr(A, "start_background", lambda r: started.append(r))
    st = A.on_run_end(run)
    assert st["state"] == "analyzing" and started == [run]


def test_prompt_only_and_broken_log_never_raise(run, tmp_path):
    assert A.on_run_end(run, analyze_too=False)["state"] == "prompt_ready"
    broken = tmp_path / "broken"
    (broken / "fr5_log").mkdir(parents=True)
    (broken / "fr5_log" / "meta.json").write_text("{}")
    st = A.on_run_end(broken)
    assert st["state"] == "failed" and "프롬프트를 만들지 못함" in st["reason"]


def test_worker_marks_done_or_failed(run, monkeypatch):
    import analysis.analyze as AN
    monkeypatch.setattr(AN, "analyze", lambda d, offer_fix, force_claude=False: {"source": "ollama", "needs_review": True})
    assert A.worker(run) == 0
    st = A.read_status(run)
    assert st["state"] == "done" and st["source"] == "ollama" and st["needs_review"] is True
    monkeypatch.setattr(AN, "analyze", lambda d, offer_fix, force_claude=False: {"source": None, "overall_assessment": "근거 부족: 연결"})
    assert A.worker(run) == 1 and A.read_status(run)["state"] == "failed"


def test_note_after_analysis_marks_stale(run, monkeypatch):
    A.write_status(run, "done", source="ollama")
    st = A.on_note_added(run)
    assert st["state"] == "stale" and "다시 분석" in st["reason"]


def test_fr5_run_end_runs_auto_and_respects_off_switch(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("GLR_RUNS_DIR", str(tmp_path))
    monkeypatch.setenv("GLR_AI_URL", "http://127.0.0.1:9")
    monkeypatch.setenv("GLR_AI_TOKEN", "t")
    r = fr5_run.start("kitting", "S2/fr5", None, False)
    fr5_run.main(["end", "done"])
    assert A.read_status(r)["state"] == "pending" and "분석 대기" in capsys.readouterr().out
    monkeypatch.setenv("GLR_RUNS_DIR", str(tmp_path / "second"))   # 같은 초에 시작하면 폴더 이름이 같다
    r2 = fr5_run.start("kitting", "S2/fr5", None, False)
    fr5_run.main(["end", "done", "--no-analyze"])
    assert A.read_status(r2) == {} and not (r2 / "prompts").exists()
