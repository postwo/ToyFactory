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
    # 분석 전 실행: 프롬프트·요약·상태·증거 사진만 있다 (analysis.auto_analyze 가 AI 서버가 꺼져 있을 때 남김)
    pending = tmp_path / "pending_run"
    (pending / "prompts").mkdir(parents=True)
    (pending / "results").mkdir()
    (pending / "evidence").mkdir()
    (pending / "fr5_log").mkdir()
    (pending / "fr5_log" / "meta.json").write_text(json.dumps({"schema": "fr5_log/1"}))
    (pending / "prompts" / "cause_prompt.txt").write_text("너는 FR5 ...")
    (pending / "results" / "summary.json").write_text(json.dumps(
        {"robot": "fr5", "task": "kitting", "outcome": {"status": "fail", "stopped_by": "MOTION_STOPPED"}}))
    (pending / "results" / "status.json").write_text(json.dumps(
        {"state": "pending", "reason": "AI 서버 연결 안 됨", "needs_review": False}))
    (pending / "evidence" / "01_orient_orange.jpg").write_bytes(b"\xff\xd8")
    (pending / "evidence" / "evidence.json").write_text(json.dumps([{"file": "01_orient_orange.jpg", "caption": "orient"}]))
    cfg = load_config()
    cfg["runs"] = {"dir": str(tmp_path)}
    return TestClient(create_app(cfg))


def test_list_runs(client):
    r = client.get("/runs", headers=AUTH)
    assert r.status_code == 200
    runs = {x["name"]: x for x in r.json()["runs"]}
    assert set(runs) == {"fr5_run", "limo_run", "pending_run"}
    fr5 = runs["fr5_run"]
    assert fr5["robot"] == "fr5" and fr5["outcome"] == "aborted" and fr5["has_fix"] is True
    assert fr5["top_cause"] == {"cause_code": "GRIP_TOO_SHALLOW", "confidence": 0.9}
    assert runs["limo_run"]["robot"] == "limo" and runs["limo_run"]["escalated"] is True
    assert fr5["state"] == "done" and fr5["has_prompt"] is False          # 상태 파일이 없는 예전 실행
    p = runs["pending_run"]
    assert p["state"] == "pending" and p["state_reason"] == "AI 서버 연결 안 됨" and p["analyzed_at"] is None
    assert p["outcome"] == "fail" and p["has_prompt"] is True and p["evidence_count"] == 1 and p["top_cause"] is None


def test_get_pending_run_returns_prompt_and_evidence(client):
    body = client.get("/runs/pending_run", headers=AUTH).json()
    assert body["analysis"] is None and body["prompt"] == "너는 FR5 ..."
    assert body["status"]["state"] == "pending"
    assert body["evidence"] == [{"file": "01_orient_orange.jpg", "caption": "orient"}]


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


def test_evidence_photo_is_served_with_token_only(client):
    r = client.get("/runs/pending_run/evidence/01_orient_orange.jpg", headers=AUTH)
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg" and r.content == b"\xff\xd8"
    assert client.get("/runs/pending_run/evidence/01_orient_orange.jpg").status_code == 401


def test_evidence_rejects_other_files(client):
    for path in ("/runs/pending_run/evidence/evidence.json", "/runs/pending_run/evidence/..%2F..%2Fx.jpg",
                 "/runs/pending_run/evidence/nope.jpg", "/runs/..%2Fetc/evidence/a.jpg"):
        assert client.get(path, headers=AUTH).status_code == 404, path


def test_rerun_starts_background_worker(client, tmp_path, monkeypatch):
    monkeypatch.setenv("PYTHONPATH", "/opt/ros/humble/lib/python3.10/site-packages")
    started = []
    monkeypatch.setattr("subprocess.Popen", lambda cmd, **kw: started.append((cmd, kw)))
    r = client.post("/runs/pending_run/analyze", json={"claude": True}, headers=AUTH)
    assert r.status_code == 202 and r.json()["state"] == "analyzing" and r.json()["requested"] == "claude"
    cmd, kw = started[0]
    assert cmd[1:4] == ["-m", "analysis.auto_analyze", str((tmp_path / "pending_run").resolve())]
    assert cmd[-2:] == ["--worker", "--claude"] and kw["env"]["GLR_AI_URL"].startswith("http://127.0.0.1")
    assert cmd[0].endswith("analysis/.venv/bin/python") and "PYTHONPATH" not in kw["env"]   # 분석 전용 venv, ROS 경로 없음
    assert json.loads((tmp_path / "pending_run" / "results" / "status.json").read_text())["state"] == "analyzing"
    # 분석 중에는 다시 누를 수 없다
    assert client.post("/runs/pending_run/analyze", json={}, headers=AUTH).status_code == 409
    assert len(started) == 1


def test_rerun_rejects_unknown_and_limo(client):
    assert client.post("/runs/nope/analyze", json={}, headers=AUTH).status_code == 404
    assert client.post("/runs/limo_run/analyze", json={}, headers=AUTH).status_code == 400
    assert client.post("/runs/pending_run/analyze", json={}).status_code == 401


def test_add_note_runs_fr5_run_note_with_analysis_venv(client, tmp_path, monkeypatch):
    import subprocess
    calls = []

    def fake_run(cmd, **kw):
        calls.append((cmd, kw))
        return subprocess.CompletedProcess(cmd, 0, stdout="메모를 남겼습니다", stderr="")
    monkeypatch.setattr("subprocess.run", fake_run)
    r = client.post("/runs/pending_run/notes", headers=AUTH,
                    json={"text": "민무늬 면을 잡으려 해서\n멈춤", "kind": "estop_reason", "item": "orange"})
    assert r.status_code == 200 and r.json()["ok"] is True
    cmd, kw = calls[0]
    assert cmd[0].endswith("analysis/.venv/bin/python") and cmd[1:4] == ["-m", "analysis.fr5_run", "note"]
    assert cmd[4] == "민무늬 면을 잡으려 해서 멈춤"                      # 줄바꿈은 한 칸으로
    assert cmd[5:] == ["--run", "pending_run", "--kind", "estop_reason", "--fail", "--item", "orange"]
    assert kw["env"]["GLR_RUNS_DIR"] == str(tmp_path.resolve()) and "PYTHONPATH" not in kw["env"]


def test_add_note_rejects_bad_requests(client):
    assert client.post("/runs/pending_run/notes", headers=AUTH, json={"text": ""}).status_code == 422
    assert client.post("/runs/pending_run/notes", headers=AUTH, json={"text": "x", "kind": "other"}).status_code == 422
    assert client.post("/runs/limo_run/notes", headers=AUTH, json={"text": "x"}).status_code == 400
    assert client.post("/runs/nope/notes", headers=AUTH, json={"text": "x"}).status_code == 404
    assert client.post("/runs/pending_run/notes", json={"text": "x"}).status_code == 401


def test_newer_summary_after_note_is_shown(client, tmp_path):
    # 분석 뒤에 메모를 남기면 summary.json 만 새로 만들어진다 → 그 요약(새 메모 포함)을 보여 준다
    import os
    import time
    res = tmp_path / "fr5_run" / "results"
    (res / "summary.json").write_text(json.dumps({"robot": "fr5", "task": "kitting",
                                                  "human_notes": [{"text": "새 메모"}], "outcome": {"status": "fail"}}))
    later = time.time() + 5
    os.utime(res / "summary.json", (later, later))
    body = client.get("/runs/fr5_run", headers=AUTH).json()
    assert body["summary"]["human_notes"][0]["text"] == "새 메모"
    assert body["analysis"]["source"] == "ollama"            # 분석 결과는 그대로


def test_chat_is_saved_and_returned_in_order(client, tmp_path):
    h = {"Authorization": f"Bearer {TOKEN}"}
    assert client.get("/runs/fr5_run", headers=h).json()["chat"] == []
    r = client.post("/runs/fr5_run/chat", headers=h, json={"who": "user", "to": "claude", "text": "왜 멈췄어?"})
    assert r.status_code == 200 and r.json()["at"]
    client.post("/runs/fr5_run/chat", headers=h, json={"who": "claude", "text": "칸 위치", "session": "s1", "ms": 3.2,
                                                        "at": "2026-11-29T13:00:00Z"})
    with open(tmp_path / "fr5_run" / "results" / "chat.jsonl", "a") as f:
        f.write("{반쯤 쓴 줄\n")
    chat = client.get("/runs/fr5_run", headers=h).json()["chat"]
    assert [c["who"] for c in chat] == ["user", "claude"] and chat[1]["session"] == "s1"


def test_chat_rejects_bad_requests(client):
    h = {"Authorization": f"Bearer {TOKEN}"}
    assert client.post("/runs/fr5_run/chat", json={"who": "user", "text": "x"}).status_code == 401
    assert client.post("/runs/nope/chat", headers=h, json={"who": "user", "text": "x"}).status_code == 404
    assert client.post("/runs/fr5_run/chat", headers=h, json={"who": "robot", "text": "x"}).status_code == 422
    assert client.post("/runs/fr5_run/chat", headers=h, json={"who": "user", "text": ""}).status_code == 422


def test_chat_moves_run_to_top_of_list(client):
    h = {"Authorization": f"Bearer {TOKEN}"}
    names = [r["name"] for r in client.get("/runs", headers=h).json()["runs"]]
    last = names[-1]
    import time
    time.sleep(0.01)
    client.post(f"/runs/{last}/chat", headers=h, json={"who": "user", "to": "ollama", "text": "질문"})
    assert client.get("/runs", headers=h).json()["runs"][0]["name"] == last
