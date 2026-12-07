"""분석 흐름 시험. Ollama 는 httpx.MockTransport, Claude Code 는 가짜 subprocess 로 바꿔 끼운다."""
import json
import subprocess

import httpx
import pytest
from fastapi.testclient import TestClient

from app.claude_code_client import ClaudeCodeClient
from app.config import load_config
from app.escalation import ScenarioState
from app.main import create_app
from app.ollama_client import OllamaClient

TOKEN = "test-token"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


def result(cause="LINE_LOST", conf=0.9, sufficient=True, assessment="라인을 놓쳐 정지함"):
    return {
        "overall_assessment": assessment,
        "findings": [{"anomaly": "line_lost",
                      "likely_causes": [{"cause_code": cause, "explanation": "근거", "confidence": conf}],
                      "evidence_sufficient": sufficient}],
        "recommended_checks": ["카메라 노출 확인"],
    }


class FakeOllama:
    """응답 목록을 차례로 돌려준다. 항목: dict(분석 결과), str(content 원문), Exception, int(HTTP 상태)."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = 0
        self.requests = []   # 보낸 요청 본문 (사진·num_ctx 확인용)

    def handler(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "qwen3.5:9b"}]})
        self.calls += 1
        self.requests.append(json.loads(request.content))
        item = self.responses.pop(0) if self.responses else 500
        if isinstance(item, Exception):
            raise item
        if isinstance(item, int):
            return httpx.Response(item)
        content = item if isinstance(item, str) else json.dumps(item, ensure_ascii=False)
        return httpx.Response(200, json={"message": {"content": content}})


class FakeClaude:
    def __init__(self, structured=None, returncode=0, raise_timeout=False):
        self.structured = structured
        self.returncode = returncode
        self.raise_timeout = raise_timeout
        self.calls = []

    def __call__(self, args, **kwargs):
        self.calls.append({"args": args, **kwargs})
        if self.raise_timeout:
            raise subprocess.TimeoutExpired(args, kwargs.get("timeout"))
        out = {"type": "result", "subtype": "success", "is_error": False,
               "result": json.dumps(self.structured), "structured_output": self.structured}
        return subprocess.CompletedProcess(args, self.returncode, stdout=json.dumps(out), stderr="")


class Clock:
    def __init__(self):
        self.now = 1_000_000.0

    def __call__(self):
        return self.now


@pytest.fixture
def make_client(tmp_path, monkeypatch):
    monkeypatch.setenv("GLR_AI_TOKEN", TOKEN)
    monkeypatch.setattr("shutil.which", lambda cmd: f"/usr/bin/{cmd}")

    def _make(ollama_responses, claude=None, clock=None, cfg_patch=None):
        cfg = load_config()
        for section, values in (cfg_patch or {}).items():
            cfg[section].update(values) if isinstance(values, dict) else cfg.__setitem__(section, values)
        fake_ollama = FakeOllama(ollama_responses)
        ollama = OllamaClient(cfg["ollama"], transport=httpx.MockTransport(fake_ollama.handler))
        ollama.retry_delay_s = 0
        fake_claude = claude or FakeClaude(result("CAMERA_TIMEOUT", 0.85))
        state = ScenarioState(tmp_path / "state.json", clock=clock or Clock())
        app = create_app(cfg, ollama=ollama, claude=ClaudeCodeClient(cfg["claude_code"], runner=fake_claude),
                         state=state)
        return TestClient(app), fake_ollama, fake_claude

    return _make


def body(scenario="S3", run_id="run_1", **extra):
    return {"run_id": run_id, "scenario": scenario, "prompt": "요약: {...}",
            "summary": {"anomalies": [{"metric": "scan.close_obstacle_ratio", "value": 0.2}]}, **extra}


def test_confident_ollama_result_is_used_without_escalation(make_client):
    client, ollama, claude = make_client([result()])
    r = client.post("/analyze", json=body(), headers=AUTH)
    assert r.status_code == 200
    data = r.json()
    assert data["source"] == "ollama"
    assert data["top_cause"] == "LINE_LOST"
    assert data["escalated"] is False
    assert data["analysis"]["status"] == "OK"
    assert claude.calls == []


@pytest.mark.parametrize("ollama_result,reason", [
    (result(conf=0.4), "LOW_CONFIDENCE"),
    (result(cause="UNKNOWN", conf=0.9), "UNKNOWN_CAUSE"),
    (result(sufficient=False), "INSUFFICIENT_EVIDENCE"),
    (result(assessment="근거 부족: 판단 불가"), "INSUFFICIENT_EVIDENCE"),
])
def test_escalates_to_claude_code(make_client, ollama_result, reason):
    client, _, claude = make_client([ollama_result])
    data = client.post("/analyze", json=body(), headers=AUTH).json()
    assert reason in data["escalation_reasons"]
    assert data["source"] == "claude_code"
    assert data["top_cause"] == "CAMERA_TIMEOUT"
    assert len(claude.calls) == 1


def test_ollama_failure_retries_then_escalates(make_client):
    client, ollama, claude = make_client([httpx.ConnectError("down"), "not json", 500])
    data = client.post("/analyze", json=body(), headers=AUTH).json()
    assert ollama.calls == 3                       # 1회 + 재시도 2회
    assert data["escalation_reasons"] == ["OLLAMA_FAILED"]
    assert data["attempts"][0]["ok"] is False
    assert data["source"] == "claude_code"


def test_ollama_retry_recovers(make_client):
    client, ollama, claude = make_client(["{broken", result()])
    data = client.post("/analyze", json=body(), headers=AUTH).json()
    assert ollama.calls == 2
    assert data["source"] == "ollama"
    assert claude.calls == []


def test_claude_code_gets_same_prompt_without_tools_or_api_key(make_client, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-should-not-leak")
    client, _, claude = make_client([result(conf=0.1)])
    client.post("/analyze", json=body(), headers=AUTH)
    call = claude.calls[0]
    args = call["args"]
    assert call["input"] == "요약: {...}"
    assert args[args.index("--tools") + 1] == ""
    assert "--json-schema" in args and "--no-session-persistence" in args
    assert "ANTHROPIC_API_KEY" not in call["env"]


def test_same_scenario_claude_code_once_per_30min(make_client):
    # 한도 기능 시험. 설정 기본값은 지금 0(제한 없음)이라 이 시험에서만 30분으로 둔다
    clock = Clock()
    client, _, claude = make_client([result(conf=0.1)] * 3, clock=clock,
                                    cfg_patch={"claude_code": {"scenario_cooldown_s": 1800}})
    first = client.post("/analyze", json=body(run_id="r1"), headers=AUTH).json()
    second = client.post("/analyze", json=body(run_id="r2"), headers=AUTH).json()
    other = client.post("/analyze", json=body(scenario="S5", run_id="r3"), headers=AUTH).json()
    assert first["source"] == "claude_code"
    assert second["source"] == "ollama"            # 한도에 걸려 Ollama 결과를 그대로 씀
    assert "호출 한도" in second["attempts"][1]["error"]
    assert other["source"] == "claude_code"        # 다른 시나리오는 따로 센다
    assert len(claude.calls) == 2

    clock.now += 1801
    client2_resp = client.post("/analyze", json=body(run_id="r4"), headers=AUTH)
    # 응답 목록이 비어 Ollama 는 500 → 실패, 30분 지나 Claude Code 다시 호출
    assert client2_resp.json()["source"] == "claude_code"
    assert len(claude.calls) == 3


def test_zero_cooldown_means_no_limit(make_client):
    # 2026-11-29 사용자: Claude Code 호출 한도는 나중에 정한다 → 설정 0 = 제한 없음
    client, _, claude = make_client([result(conf=0.1)] * 3, cfg_patch={"claude_code": {"scenario_cooldown_s": 0}})
    sources = [client.post("/analyze", json=body(run_id=f"r{i}"), headers=AUTH).json()["source"] for i in range(3)]
    assert sources == ["claude_code"] * 3 and len(claude.calls) == 3


def test_repeated_same_cause_escalates(make_client):
    client, _, claude = make_client([result(), result()], claude=FakeClaude(result("LINE_LOST", 0.95)))
    first = client.post("/analyze", json=body(run_id="r1"), headers=AUTH).json()
    second = client.post("/analyze", json=body(run_id="r2"), headers=AUTH).json()
    assert first["escalated"] is False
    assert second["escalation_reasons"] == ["REPEATED_FAILURE"]
    assert second["source"] == "claude_code"


def test_rules_fallback_when_everything_fails(make_client):
    client, _, _ = make_client([500, 500, 500], claude=FakeClaude(returncode=1))
    data = client.post("/analyze", json=body(), headers=AUTH).json()
    assert data["source"] == "rules"
    assert data["analysis"]["status"] == "RULES"
    assert data["top_cause"] == "OBSTACLE"
    assert data["top_confidence"] == 0.3


def test_rules_fallback_unknown_without_evidence(make_client):
    client, _, _ = make_client([500] * 3, claude=FakeClaude(raise_timeout=True))
    data = client.post("/analyze", json=body(summary={}), headers=AUTH).json()
    assert data["source"] == "rules"
    assert data["top_cause"] == "UNKNOWN"
    assert "시간 초과" in data["attempts"][1]["error"]


def test_rules_uses_direct_cause_code(make_client):
    client, _, _ = make_client([500] * 3, claude=FakeClaude(returncode=1))
    data = client.post("/analyze", json=body(summary={"cell": {"cause_code": "ITEM_MISSING"}}),
                       headers=AUTH).json()
    assert data["top_cause"] == "ITEM_MISSING"


def test_skip_ollama_while_robot_busy(make_client):
    client, ollama, claude = make_client([result()], cfg_patch={"skip_ollama_while_robot_busy": True})
    data = client.post("/analyze", json=body(robot_busy=True), headers=AUTH).json()
    assert ollama.calls == 0
    assert data["attempts"][0]["skipped"] is True
    assert data["escalation_reasons"] == ["OLLAMA_SKIPPED"]


def test_claude_code_disabled(make_client):
    client, _, claude = make_client([result(conf=0.1)], cfg_patch={"claude_code": {"enabled": False}})
    data = client.post("/analyze", json=body(), headers=AUTH).json()
    assert data["source"] == "ollama"
    assert claude.calls == []


def test_out_of_range_confidence_is_nulled(make_client):
    client, _, _ = make_client([result(conf=1.7)], cfg_patch={"claude_code": {"enabled": False}})
    data = client.post("/analyze", json=body(), headers=AUTH).json()
    cause = data["analysis"]["findings"][0]["likely_causes"][0]
    assert cause["confidence"] is None
    assert "LOW_CONFIDENCE" in data["escalation_reasons"]


def test_auth(make_client, monkeypatch):
    client, _, _ = make_client([result()])
    assert client.post("/analyze", json=body()).status_code == 401
    assert client.post("/analyze", json=body(), headers={"Authorization": "Bearer x"}).status_code == 401
    monkeypatch.delenv("GLR_AI_TOKEN")
    assert client.post("/analyze", json=body(), headers=AUTH).status_code == 503


def test_allowed_ips(make_client):
    client, _, _ = make_client([result()], cfg_patch={"auth": {"allowed_ips": ["10.0.0.1"]}})
    assert client.post("/analyze", json=body(), headers=AUTH).status_code == 403


def test_prompt_too_long(make_client):
    client, _, _ = make_client([result()], cfg_patch={"analysis": {"max_prompt_chars": 5}})
    assert client.post("/analyze", json=body(), headers=AUTH).status_code == 413


def test_health_reports_ollama_and_queue(make_client):
    client, _, _ = make_client([])
    data = client.get("/health").json()
    assert data["ollama_connected"] is True
    assert data["ollama_model_ready"] is True
    assert data["claude_code_available"] is True
    assert data["queue_length"] == 0


def test_state_survives_restart(tmp_path):
    clock = Clock()
    s1 = ScenarioState(tmp_path / "state.json", clock=clock)
    s1.mark_claude("S3")
    s1.record_cause("S3", "LINE_LOST")
    s2 = ScenarioState(tmp_path / "state.json", clock=clock)
    assert s2.previous_causes("S3") == ["LINE_LOST"]
    assert s2.claude_wait_s("S3", 1800) == 1800


def test_rules_map_fr5_metrics():
    """Ollama·Claude Code 를 못 쓸 때 FR5 요약의 예비 플래그가 원인 코드로 바뀐다."""
    from app.rules import analyze_by_rules
    summary = {"robot": "fr5",
               "failures": [{"step": "carry", "cause_code": "DROP_IN_CARRY"}],
               "anomalies": [{"metric": "fr5.gripper.holding_lost", "value": 1},
                             {"metric": "fr5.grip.shallow", "value": ["pineapple"]},
                             {"metric": "fr5.carry.fast", "value": ["pineapple"]}]}
    codes = [c["cause_code"] for f in analyze_by_rules(summary, "test")["findings"] for c in f["likely_causes"]]
    assert codes == ["DROP_IN_CARRY", "DROP_IN_CARRY", "GRIP_TOO_SHALLOW", "CARRY_SPEED_HIGH"]


def test_evidence_photos_go_to_ollama_and_claude_only_from_runs_dir(make_client, tmp_path):
    # 2026-11-29: 분석은 사진 경로만 보내고 AI 서버가 runs 폴더 안의 사진만 읽어 Ollama·Claude 에 준다
    runs = tmp_path / "runs"
    ev = runs / "r1" / "evidence"
    ev.mkdir(parents=True)
    (ev / "01_orient_orange.jpg").write_bytes(b"\xff\xd8fake")
    outside = tmp_path / "secret.jpg"
    outside.write_bytes(b"\xff\xd8no")
    client, ollama, claude = make_client([result("UNKNOWN", 0.2)], cfg_patch={"runs": {"dir": str(runs)}})
    summary = {"robot": "fr5", "outcome": {"status": "fail", "stopped_by": "MOTION_STOPPED",
                                           "motion_stopped_midway": {"step": "grasp", "item": "orange"}}}
    r = client.post("/analyze", headers=AUTH, json=body(
        scenario="S2/fr5", summary=summary,
        evidence=[{"path": str(ev / "01_orient_orange.jpg"), "caption": "orient orange"},
                  {"path": str(outside), "caption": "밖"}]))
    data = r.json()
    sent = ollama.requests[0]
    msg = sent["messages"][0]
    assert len(msg["images"]) == 1 and "사진 1: orient orange" in msg["content"] and "밖" not in msg["content"]
    assert sent["options"]["num_ctx"] == 16384
    call = claude.calls[0]                                   # UNKNOWN → 넘김
    assert call["args"][call["args"].index("--tools") + 1] == "Read"
    assert "01.jpg: orient orange" in call["input"]
    assert data["needs_review"] is False or data["source"] == "claude_code"


def test_no_escalate_skips_claude_and_needs_review(make_client):
    client, _, claude = make_client([result("UNKNOWN", 0.2)])
    summary = {"robot": "fr5", "outcome": {"status": "fail", "motion_stopped_midway": {"step": "place"}}}
    data = client.post("/analyze", headers=AUTH, json=body(summary=summary, no_escalate=True)).json()
    assert claude.calls == [] and data["source"] == "ollama"
    assert data["needs_review"] is True and "비상정지" in data["review_reason"]


def test_no_evidence_keeps_claude_without_tools(make_client):
    client, _, claude = make_client([result("UNKNOWN", 0.2)])
    client.post("/analyze", json=body(), headers=AUTH)
    args = claude.calls[0]["args"]
    assert args[args.index("--tools") + 1] == "" and "--allowedTools" not in args


def test_force_claude_skips_ollama(make_client):
    client, ollama, claude = make_client([result()])
    data = client.post("/analyze", json=body(force_claude=True), headers=AUTH).json()
    assert data["source"] == "claude_code" and data["escalation_reasons"] == ["USER_REQUEST"]
    assert ollama.calls == 0 and len(claude.calls) == 1
    assert data["attempts"][0]["skipped"] is True
