"""POST /voice/interpret 시험. 진짜 claude 대신 가짜 subprocess 를 끼운다."""
import json
import subprocess
from pathlib import Path
from datetime import date
from types import SimpleNamespace

import pytest
import yaml
from fastapi.testclient import TestClient

from app.claude_cli import ClaudeCli
from app.config import load_config
from app.gpu_libs import preload_cuda_libraries
from app.main import create_app
from app.schedule import Schedule
from app.synthesizer import Synthesizer
from app.transcriber import Transcriber
from app.voice import VoiceInterpreter
from app.weather import Weather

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
    assert call["input"].endswith("이번에 작업자가 한 말:\n레몬 먼저 해줘")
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


# ---- 일상 대화 ----
def test_chat_returns_a_reply_and_sends_recent_history(setup):
    client, fake = setup
    fake.data = {"intent": "chat", "reply": "네, 좋은 하루예요."}
    history = [{"role": "user", "text": f"말{i}"} for i in range(10)] + [{"role": "assistant", "text": "반가워요"}]
    r = client.post("/voice/interpret", headers=AUTH, json={"text": "안녕", "history": history})
    assert r.status_code == 200 and r.json()["reply"] == "네, 좋은 하루예요."
    sent = fake.calls[0]["input"]
    assert "말4" not in sent and "말5" in sent and "토톡: 반가워요" in sent


def test_reply_is_only_for_chat(setup):
    client, fake = setup
    fake.data = {"intent": "status", "reply": "지금 잘 돌아가요"}
    assert post(client, "지금 어때").json()["reply"] is None
    fake.data = {"intent": "chat"}
    assert post(client, "음").json()["intent"] == "unknown"
    fake.data = {"intent": "chat", "reply": "가" * 500}
    assert len(post(client, "얘기해줘").json()["reply"]) == 200


# ---- 날씨·일정 ----
FORECAST = {"current": {"temperature_2m": 3.4, "weather_code": 0},
            "daily": {"weather_code": [3, 63], "temperature_2m_max": [7.6, 5.2], "temperature_2m_min": [-1.2, 0.4],
                      "precipitation_probability_max": [10, 80]}}


def info_client(monkeypatch, tmp_path, fetch=lambda *a: FORECAST, items=None):
    monkeypatch.setenv("GLR_AI_TOKEN", TOKEN)
    cfg = load_config()
    path = tmp_path / "schedule.yaml"
    if items is not None:
        path.write_text(yaml.safe_dump({"items": items}, allow_unicode=True), encoding="utf-8")
    return TestClient(create_app(cfg, weather=Weather(cfg["voice"]["weather"], fetch),
                                 schedule=Schedule(path, today=lambda: date(2026, 11, 30))))   # 월요일


def get(client, url):
    return client.get(url, headers=AUTH)


def test_weather_today_and_tomorrow_is_cached(monkeypatch, tmp_path):
    calls = []
    client = info_client(monkeypatch, tmp_path, lambda url, params, timeout: calls.append(params) or FORECAST)
    today = get(client, "/voice/weather").json()
    assert (today["condition"], today["now_c"], today["min_c"], today["max_c"]) == ("맑음", 3, -1, 8)
    tomorrow = get(client, "/voice/weather?day=tomorrow").json()
    assert (tomorrow["condition"], tomorrow["now_c"], tomorrow["rain_percent"]) == ("비", None, 80)
    assert len(calls) == 1 and set(calls[0]) >= {"latitude", "longitude"} and "name" not in calls[0]
    assert get(client, "/voice/weather?day=never").status_code == 400
    assert client.get("/voice/weather").status_code == 401


def test_weather_failure_is_reported(monkeypatch, tmp_path):
    def down(*args):
        raise OSError("no network")

    assert get(info_client(monkeypatch, tmp_path, down), "/voice/weather").status_code == 502


def test_schedule_by_date_and_weekday(monkeypatch, tmp_path):
    items = [{"date": "2026-12-01", "time": "14:00", "title": "회의"}, {"every": ["mon"], "time": "09:30", "title": "점검"},
             {"every": "daily", "time": "18:00", "title": "정리"}]
    client = info_client(monkeypatch, tmp_path, items=items)
    assert [i["title"] for i in get(client, "/voice/schedule").json()["items"]] == ["점검", "정리"]
    assert [i["title"] for i in get(client, "/voice/schedule?day=tomorrow").json()["items"]] == ["회의", "정리"]


def test_schedule_missing_or_broken_file(monkeypatch, tmp_path):
    assert get(info_client(monkeypatch, tmp_path), "/voice/schedule").json()["configured"] is False
    assert get(info_client(monkeypatch, tmp_path, items=[{"every": "daily"}]), "/voice/schedule").status_code == 502


def test_weather_for_any_city(monkeypatch, tmp_path):
    calls = []

    def fetch(url, params, timeout):
        calls.append(params)
        if "name" in params:
            if params["name"] == "Nowhere":
                return {}
            return {"results": [{"latitude": 35.7, "longitude": 139.7, "country": "일본"}]}
        return FORECAST

    client = info_client(monkeypatch, tmp_path, fetch)
    body = client.get("/voice/weather", params={"place": "Tokyo", "label": "도쿄"}, headers=AUTH).json()
    assert body["found"] and body["place"] == "일본 도쿄"
    assert calls[0]["name"] == "Tokyo" and calls[1]["latitude"] == 35.7
    assert get(client, "/voice/weather").json()["place"] == "서울"
    missing = client.get("/voice/weather", params={"place": "Nowhere", "label": "없는곳"}, headers=AUTH).json()
    assert missing == {"found": False, "place": "없는곳", "day": "today"}
    assert client.get("/voice/weather", params={"place": "x" * 61}, headers=AUTH).status_code == 422


def test_place_is_only_for_weather(setup):
    client, fake = setup
    fake.data = {"intent": "weather", "day": "tomorrow", "place": "Paris", "place_ko": "파리"}
    assert (post(client, "내일 파리 날씨").json()["place"], post(client, "내일 파리 날씨").json()["place_ko"]) == ("Paris", "파리")
    fake.data = {"intent": "status", "place": "Paris"}
    assert post(client, "상태").json()["place"] is None


# ---- 모델 자동 반납 ----
class FakeTimer:
    def __init__(self, seconds, task):
        self.seconds, self.task, self.cancelled = seconds, task, False

    def start(self):
        pass

    def cancel(self):
        self.cancelled = True


def test_unloads_model_after_idle_and_loads_again():
    timers, loads = [], []

    def timer(seconds, task):
        timers.append(FakeTimer(seconds, task))
        return timers[-1]

    def loader(_):
        loads.append(1)
        return FakeWhisper()

    transcriber = Transcriber({"enabled": True, "idle_unload_s": 300}, loader=loader, timer=timer)
    assert not transcriber.loaded
    transcriber.transcribe(b"a")
    transcriber.transcribe(b"a")
    assert len(loads) == 1 and transcriber.loaded
    assert (timers[0].cancelled, timers[1].cancelled, timers[1].seconds) == (True, False, 300)
    timers[1].task()
    assert not transcriber.loaded
    transcriber.transcribe(b"a")
    assert len(loads) == 2


def test_keeps_model_when_idle_unload_is_off():
    timers = []
    transcriber = Transcriber({"enabled": True}, loader=lambda _: FakeWhisper(), timer=lambda *a: timers.append(a))
    transcriber.transcribe(b"a")
    assert transcriber.loaded and timers == []


def test_preloads_installed_cuda_libraries(tmp_path):
    (tmp_path / "nvidia/cublas/lib").mkdir(parents=True)
    (tmp_path / "nvidia/cublas/lib/libcublas.so.12").touch()
    opened = []
    loaded = preload_cuda_libraries([str(tmp_path)], load=lambda path, mode: opened.append(path))
    assert loaded == opened and len(opened) == 1
