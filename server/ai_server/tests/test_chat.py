"""POST /chat 시험. 진짜 claude 대신 가짜 subprocess 를 끼운다."""
import json
import subprocess

import pytest
from fastapi.testclient import TestClient

from app.chat import ClaudeChat
from app.config import load_config
from app.main import create_app

TOKEN = "test-token"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


class FakeClaude:
    def __init__(self, result="얕게 잡아서 떨어졌습니다.", session="11111111-2222-3333-4444-555555555555", code=0):
        self.calls = []
        self.result, self.session, self.code = result, session, code

    def __call__(self, args, **kw):
        self.calls.append({"args": args, **kw})
        out = json.dumps({"subtype": "success", "is_error": False, "result": self.result, "session_id": self.session})
        return subprocess.CompletedProcess(args, self.code, stdout=out, stderr="boom" if self.code else "")


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setenv("GLR_AI_TOKEN", TOKEN)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "should-be-removed")
    run = tmp_path / "runs" / "fr5_run"
    (run / "results").mkdir(parents=True)
    (run / "fr5_log").mkdir()
    (run / "results" / "analysis.json").write_text(json.dumps({
        "summary": {"robot": "fr5", "outcome": {"status": "aborted"}},
        "analysis": {"overall_assessment": "운반 중 놓침", "findings": []}}))
    cfg = load_config()
    cfg["runs"] = {"dir": str(tmp_path / "runs")}
    cfg["claude_code"]["enabled"] = True
    fake = FakeClaude()
    chat = ClaudeChat(cfg["claude_code"], tmp_path, tmp_path / "runs", runner=fake)
    chat.available = lambda: True
    return TestClient(create_app(cfg, chat=chat)), fake, tmp_path


def test_first_question_sends_context_read_only(setup):
    client, fake, repo = setup
    r = client.post("/chat", headers=AUTH, json={"run": "fr5_run", "message": "왜 떨어졌어?"})
    assert r.status_code == 200
    assert r.json() == {"session": fake.session, "md": fake.result, "plan": False}
    call = fake.calls[0]
    args = call["args"]
    assert args[args.index("--tools") + 1] == "Read,Grep,Glob"
    assert "Read(**/.env)" in args[args.index("--disallowedTools") + 1]
    assert "--resume" not in args
    assert "운반 중 놓침" in call["input"] and "왜 떨어졌어?" in call["input"]
    assert call["cwd"] == repo and "ANTHROPIC_API_KEY" not in call["env"]


def test_follow_up_resumes_session_without_context(setup):
    client, fake, _ = setup
    r = client.post("/chat", headers=AUTH, json={"run": "fr5_run", "message": "더 자세히", "session_id": fake.session})
    assert r.status_code == 200
    args = fake.calls[0]["args"]
    assert args[args.index("--resume") + 1] == fake.session
    assert "운반 중 놓침" not in fake.calls[0]["input"]


def test_fix_request_asks_for_plan_only(setup):
    client, fake, _ = setup
    r = client.post("/chat", headers=AUTH, json={"run": "fr5_run", "message": "고쳐줘"})
    assert r.status_code == 200 and r.json()["plan"] is False
    assert "수정 계획만" in fake.calls[0]["input"]


def test_errors(setup):
    client, fake, _ = setup
    assert client.post("/chat", json={"run": "fr5_run", "message": "x"}).status_code == 401
    assert client.post("/chat", headers=AUTH, json={"run": "nope", "message": "x"}).status_code == 404
    assert client.post("/chat", headers=AUTH, json={"run": "fr5_run", "message": "x", "session_id": "../bad"}).status_code == 502
    fake.code = 1
    assert client.post("/chat", headers=AUTH, json={"run": "fr5_run", "message": "x"}).status_code == 502
