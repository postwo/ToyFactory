"""POST /voice/interpret 시험. 진짜 claude 대신 가짜 subprocess 를 끼운다."""
import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml
from fastapi.testclient import TestClient

from app.claude_cli import ClaudeCli
from app.config import load_config
from app.main import create_app
from app.synthesizer import Synthesizer
from app.transcriber import Transcriber
from app.voice import VoiceInterpreter

TOKEN = "test-token"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


class FakeClaude:
    def __init__(self):
        self.calls = []
        self.data = {"intent": "reorder", "fruit": "lemon", "position": "first"}
        self.code = 0

    def __call__(self, args, **kw):
        self.calls.append({"args": args, **kw})
        out = json.dumps({"subtype": "success", "is_error": False, "structured_output": self.data})
        return subprocess.CompletedProcess(args, self.code, stdout=out, stderr="boom" if self.code else "")


@pytest.fixture
def setup(monkeypatch):
    monkeypatch.setenv("GLR_AI_TOKEN", TOKEN)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "should-be-removed")
    cfg = load_config()
    fake = FakeClaude()
    voice = VoiceInterpreter(cfg["voice"], ClaudeCli(runner=fake))
    voice.available = lambda: True
    return TestClient(create_app(cfg, voice=voice)), fake


def post(client, text, headers=AUTH):
    return client.post("/voice/interpret", headers=headers, json={"text": text})


def test_interprets_without_tools_or_api_key(setup):
    client, fake = setup
    r = post(client, "레몬 먼저 해줘")
    assert r.status_code == 200
    assert {k: r.json()[k] for k in ("intent", "fruit", "position")} == fake.data
    call = fake.calls[0]
    assert call["args"][call["args"].index("--tools") + 1] == ""
    assert "--no-session-persistence" in call["args"]
    assert call["input"] == "레몬 먼저 해줘"
    assert "ANTHROPIC_API_KEY" not in call["env"]
    assert "Gesture-Logistics-Robot" not in str(call["cwd"])


def test_requires_token(setup):
    client, fake = setup
    assert post(client, "지금 뭐 해?", headers={}).status_code == 401
    assert fake.calls == []


def test_drops_values_outside_the_list(setup):
    client, fake = setup
    fake.data = {"intent": "reorder", "fruit": "banana", "position": "middle"}
    body = post(client, "바나나 가운데").json()
    assert (body["fruit"], body["position"]) == (None, None)


@pytest.mark.parametrize("data", [None, {}, {"intent": "estop"}])
def test_bad_output_is_an_error(setup, data):
    client, fake = setup
    fake.data = data
    assert post(client, "뭐라고").status_code == 502


def test_failed_process_and_too_long_text(setup):
    client, fake = setup
    assert post(client, "가" * 201).status_code == 400
    assert post(client, "   ").status_code == 400
    assert fake.calls == []
    fake.code = 1
    assert post(client, "지금 뭐 해?").status_code == 502


def test_fruit_ids_match_robot_config():
    root = Path(__file__).resolve().parents[3]
    system = yaml.safe_load((root / "ros/src/glr_bringup/config/system.yaml").read_text())
    voice = VoiceInterpreter(load_config()["voice"])
    assert set(voice.fruits) == set(system["workflow"]["fruits"])
    assert "{fruits}" not in voice.system_prompt and "watermelon=수박" in voice.system_prompt
    assert voice.name == "토톡" and "{name}" not in voice.system_prompt and "토톡" in voice.system_prompt


# ---- 녹음 → 글자 ----
class FakeWhisper:
    def __init__(self, texts=(" 레몬 먼저", " 해줘"), error=None):
        self.calls, self.texts, self.error = [], texts, error

    def transcribe(self, audio, **kw):
        self.calls.append((audio.read(), kw))
        if self.error:
            raise self.error
        return [SimpleNamespace(text=t) for t in self.texts], None


def stt_client(monkeypatch, model, **overrides):
    monkeypatch.setenv("GLR_AI_TOKEN", TOKEN)
    cfg = load_config()
    stt = {**cfg["voice"]["stt"], **overrides}
    transcriber = Transcriber(stt, ["수박", "레몬"], loader=lambda _: model)
    return TestClient(create_app(cfg, transcriber=transcriber))


def upload(client, audio, headers=AUTH):
    return client.post("/voice/transcribe", headers={**headers, "Content-Type": "audio/webm"}, content=audio)


def test_transcribes_in_korean_with_fruit_hint(monkeypatch):
    model = FakeWhisper()
    r = upload(stt_client(monkeypatch, model), b"sound")
    assert r.status_code == 200 and r.json()["text"] == "레몬 먼저 해줘"
    audio, options = model.calls[0]
    assert audio == b"sound" and options["language"] == "ko" and "수박, 레몬" in options["initial_prompt"]


def test_transcribe_rejects(monkeypatch):
    model = FakeWhisper()
    client = stt_client(monkeypatch, model, max_audio_bytes=4)
    assert upload(client, b"ok", headers={}).status_code == 401
    assert upload(client, b"").status_code == 400
    assert upload(client, b"too long").status_code == 413
    assert model.calls == []
    assert upload(stt_client(monkeypatch, model, enabled=False), b"a").status_code == 502
    assert upload(stt_client(monkeypatch, FakeWhisper(error=RuntimeError("bad audio"))), b"a").status_code == 502


def test_drops_segments_that_are_probably_not_speech(monkeypatch):
    model = FakeWhisper()
    model.transcribe = lambda audio, **kw: ([SimpleNamespace(text="네", no_speech_prob=0.9),
                                             SimpleNamespace(text="레몬", no_speech_prob=0.1)], None)
    assert upload(stt_client(monkeypatch, model), b"a").json()["text"] == "레몬"


# ---- 답 → 소리 ----
def tts_client(monkeypatch, chunks=(b"ID3", b"data"), error=None, **overrides):
    monkeypatch.setenv("GLR_AI_TOKEN", TOKEN)
    cfg = load_config()
    calls = []

    async def source(text, settings):
        calls.append((text, settings["voice"]))
        if error:
            raise error
        for chunk in chunks:
            yield chunk

    synthesizer = Synthesizer({**cfg["voice"]["tts"], **overrides}, source)
    return TestClient(create_app(cfg, synthesizer=synthesizer)), calls


def speak(client, text, headers=AUTH):
    return client.post("/voice/speak", headers=headers, json={"text": text})


def test_speaks_with_configured_voice(monkeypatch):
    client, calls = tts_client(monkeypatch)
    r = speak(client, " 바꿨습니다. ")
    assert r.status_code == 200 and r.content == b"ID3data" and r.headers["content-type"] == "audio/mpeg"
    assert calls == [("바꿨습니다.", "ko-KR-SunHiNeural")]


def test_speak_rejects(monkeypatch):
    client, calls = tts_client(monkeypatch, max_chars=3)
    assert speak(client, "네", headers={}).status_code == 401
    assert speak(client, "   ").status_code == 400
    assert speak(client, "네네네네").status_code == 400
    assert calls == []
    assert speak(tts_client(monkeypatch, enabled=False)[0], "네").status_code == 502
    assert speak(tts_client(monkeypatch, error=OSError("no network"))[0], "네").status_code == 502
    assert speak(tts_client(monkeypatch, chunks=())[0], "네").status_code == 502


def test_retries_a_failed_synthesis(monkeypatch):
    monkeypatch.setenv("GLR_AI_TOKEN", TOKEN)
    cfg = load_config()
    calls = []

    async def source(text, settings):
        calls.append(text)
        if len(calls) == 1:
            raise OSError("reset")
        yield b"ok"

    client = TestClient(create_app(cfg, synthesizer=Synthesizer(cfg["voice"]["tts"], source)))
    assert speak(client, "네").content == b"ok" and len(calls) == 2
