"""대시보드 "AI 대화" 의 말 해석 (POST /voice/interpret).

작업자의 말 한 마디를 Claude Code 로 정해진 JSON 의도로 바꾼다. 일상 대화(chat)면 대답 문장도 함께 받는다.
- 도구를 모두 끄고, 세션을 저장하지 않으며, 빈 임시 폴더에서 실행한다 (실행 공통부는 app.claude_cli)
- 모델·시간 제한·프롬프트·과일 이름 파일은 config/ai_server.yaml 의 voice 에 있다
- 작업에 관한 답은 대시보드가 메인 서버의 값으로 만든다. 여기서는 로봇·주문에 접근하지 않는다
"""
from __future__ import annotations

import json
import tempfile
import time
from datetime import datetime

from app.claude_cli import ClaudeCli, ClaudeCliError
from app.config import resolve_path

# 대시보드(features/voice/domain/types.ts)와 맞춰야 하는 약속
INTENTS = ("status", "stop_reason", "remaining", "order", "kitbox", "reorder", "weather", "schedule", "analysis", "chat", "forbidden", "unknown")
DAYS = ("today", "tomorrow")
POSITIONS = ("first", "last", "reverse", "card", "swap")


class VoiceError(RuntimeError):
    pass


class VoiceInterpreter:
    def __init__(self, cfg: dict, cli: ClaudeCli | None = None):
        self.enabled = bool(cfg.get("enabled"))
        self.model = cfg.get("model") or ""
        self.timeout_s = float(cfg.get("timeout_s", 30))
        self.max_chars = int(cfg.get("max_chars", 200))
        self.history_turns = int(cfg.get("history_turns", 6))
        self.max_reply_chars = int(cfg.get("max_reply_chars", 200))
        self.cli = cli or ClaudeCli()
        self.fruits: dict[str, str] = self._load_json(cfg.get("fruit_names_file"))
        self.name: str = self._load_json(cfg.get("assistant_file")).get("name", "")
        names = ", ".join(f"{fid}={ko}" for fid, ko in self.fruits.items())
        self.system_prompt = str(cfg.get("system_prompt", "")).replace("{fruits}", names).replace("{name}", self.name)

    @staticmethod
    def _load_json(path: str | None) -> dict[str, str]:
        return json.loads(resolve_path(path).read_text(encoding="utf-8")) if path else {}

    def available(self) -> bool:
        return self.enabled and bool(self.fruits) and self.cli.available()

    def schema(self) -> dict:
        return {
            "type": "object",
            "properties": {
                "intent": {"type": "string", "enum": list(INTENTS)},
                "fruit": {"type": "string", "enum": list(self.fruits)},
                "position": {"type": "string", "enum": list(POSITIONS)},
                "fruit2": {"type": "string", "enum": list(self.fruits)},
                "reply": {"type": "string"},
                "day": {"type": "string", "enum": list(DAYS)},
                "place": {"type": "string"},
                "place_ko": {"type": "string"},
            },
            "required": ["intent"],
            "additionalProperties": False,
        }

    def build_args(self) -> list[str]:
        args = [
            "--tools", "",
            "--no-session-persistence",
            "--json-schema", json.dumps(self.schema(), ensure_ascii=False),
            "--system-prompt", self.system_prompt,
        ]
        return args + ["--model", self.model] if self.model else args

    def build_prompt(self, text: str, history: list[dict]) -> str:
        """지금 시각과 최근 대화를 붙인다. 분류할 말은 맨 끝에 둔다."""
        lines = [f"지금 시각: {datetime.now():%Y-%m-%d %H:%M}"]
        recent = history[-self.history_turns:] if self.history_turns > 0 else []
        if recent:
            lines.append("이전 대화 (참고만 한다):")
            lines += [f"{'작업자' if h['role'] == 'user' else self.name}: {h['text'][:self.max_chars]}" for h in recent]
        return "\n".join([*lines, "이번에 작업자가 한 말:", text])

    def interpret(self, text: str, history: list[dict] | None = None) -> dict:
        """반환: {"intent", "fruit"|None, "position"|None, "reply"|None, "day", "place"|None, "place_ko"|None, "elapsed_s"}."""
        text = text.strip()
        if not text:
            raise ValueError("말이 비어 있음")
        if len(text) > self.max_chars:
            raise ValueError(f"말이 {len(text)}자로 한도 {self.max_chars}자를 넘음")
        if not self.available():
            raise VoiceError("Claude Code 를 쓸 수 없음 (설치·설정 확인)")

        started = time.monotonic()
        with tempfile.TemporaryDirectory(prefix="glr_voice_") as cwd:
            try:
                out = self.cli.run(self.build_args(), self.build_prompt(text, history or []), cwd=cwd, timeout_s=self.timeout_s)
            except ClaudeCliError as exc:
                raise VoiceError(str(exc)) from exc
        return {**self._check(out.get("structured_output")), "elapsed_s": round(time.monotonic() - started, 2)}

    @staticmethod
    def _name(value) -> str | None:
        return str(value or "").strip()[:60] or None

    def _check(self, data) -> dict:
        """형식을 믿지 않고 다시 확인한다. 어긋난 값은 버린다."""
        if not isinstance(data, dict) or data.get("intent") not in INTENTS:
            raise VoiceError("해석 결과 형식 오류")
        fruit, fruit2, position = data.get("fruit"), data.get("fruit2"), data.get("position")
        intent, reply = data["intent"], str(data.get("reply") or "").strip()
        # 대답 문장은 잡담에만 쓴다. 대답이 없는 잡담은 못 알아들은 것으로 본다
        if intent == "chat" and not reply:
            intent = "unknown"
        return {
            "intent": intent,
            "reply": reply[:self.max_reply_chars] if intent == "chat" else None,
            "day": data.get("day") if data.get("day") in DAYS else "today",
            "place": self._name(data.get("place")) if intent == "weather" else None,
            "place_ko": self._name(data.get("place_ko")) if intent == "weather" else None,
            "fruit": fruit if fruit in self.fruits else None,
            "position": position if position in POSITIONS else None,
            "fruit2": fruit2 if position == "swap" and fruit2 in self.fruits else None,
        }
