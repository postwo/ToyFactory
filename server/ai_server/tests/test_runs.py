"""GET /runs, /runs/{name} 시험. 임시 runs/ 폴더에 분석 결과를 만들어 읽는다."""
import json

import pytest
from fastapi.testclient import TestClient

from app.config import load_config
from app.main import create_app

TOKEN = "test-token"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


def write_run(root, name, summary, analysis, *, fr5=False, fix=None):
    d = root / name
    (d / "results").mkdir(parents=True)
    if fr5:
        (d / "fr5_log").mkdir()
    (d / "results" / "analysis.json").write_text(json.dumps({"summary": summary, "analysis": analysis}))
    if fix:
        (d / "results" / "fix.md").write_text(fix)


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("GLR_AI_TOKEN", TOKEN)
    write_run(tmp_path, "fr5_run", {"robot": "fr5", "task": "kitting", "scenario": "S2",
                                    "outcome": {"status": "aborted", "items_placed": 3, "items_planned": 10,
                                                "stopped_by": "DROP_IN_CARRY"}},
              {"source": "ollama", "escalated": False, "findings": [{"likely_causes": [
                  {"cause_code": "CARRY_SPEED_HIGH", "confidence": 0.6},
                  {"cause_code": "GRIP_TOO_SHALLOW", "confidence": 0.9}]}]},
              fr5=True, fix="# 기록")
    write_run(tmp_path, "limo_run", {"scenario": "S1"}, {"source": "claude_code", "escalated": True})
    (tmp_path / "no_result").mkdir()
    cfg = load_config()
    cfg["runs"] = {"dir": str(tmp_path)}
    return TestClient(create_app(cfg))


def test_list_runs(client):
    r = client.get("/runs", headers=AUTH)
    assert r.status_code == 200
    runs = {x["name"]: x for x in r.json()["runs"]}
    assert set(runs) == {"fr5_run", "limo_run"}
    fr5 = runs["fr5_run"]
    assert fr5["robot"] == "fr5" and fr5["outcome"] == "aborted" and fr5["has_fix"] is True
    assert fr5["top_cause"] == {"cause_code": "GRIP_TOO_SHALLOW", "confidence": 0.9}
    assert runs["limo_run"]["robot"] == "limo" and runs["limo_run"]["escalated"] is True


def test_get_run_includes_fix(client):
    r = client.get("/runs/fr5_run", headers=AUTH)
    assert r.status_code == 200
    body = r.json()
    assert body["summary"]["task"] == "kitting" and body["fix_md"] == "# 기록"


def test_get_run_rejects_bad_names(client):
    assert client.get("/runs/no_result", headers=AUTH).status_code == 404
    assert client.get("/runs/..%2Fetc", headers=AUTH).status_code == 404


def test_runs_need_token(client):
    assert client.get("/runs").status_code == 401


def test_cors_allows_dashboard(client):
    r = client.options("/runs", headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET",
                                         "Access-Control-Request-Headers": "authorization"})
    assert r.headers.get("access-control-allow-origin") == "http://localhost:5173"
