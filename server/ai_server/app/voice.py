"""대시보드 "AI 대화" 의 말 해석 (POST /voice/interpret).

작업자의 말 한 마디를 Claude Code 로 정해진 JSON 의도로 바꾼다. 해석만 한다.
- 도구를 모두 끄고, 세션을 저장하지 않으며, 빈 임시 폴더에서 실행한다 (실행 공통부는 app.claude_cli)
- 모델·시간 제한·프롬프트·과일 이름 파일은 config/ai_server.yaml 의 voice 에 있다
- 답은 대시보드가 메인 서버의 값으로 만든다. 여기서는 로봇·주문에 접근하지 않는다
"""
from __future__ import annotations

import json
import tempfile
import time

from app.claude_cli import ClaudeCli, ClaudeCliError
from app.config import resolve_path

# 대시보드(features/voice/domain/types.ts)와 맞춰야 하는 약속
INTENTS = ("status", "stop_reason", "remaining", "order", "reorder", "forbidden", "unknown")
POSITIONS = ("first", "last", "reverse", "card")


class VoiceError(RuntimeError):
    pass


class VoiceInterpreter:
    def __init__(self, cfg: dict, cli: ClaudeCli | None = None):
        self.enabled = bool(cfg.get("enabled"))
        self.model = cfg.get("model") or ""
        self.timeout_s = float(cfg.get("timeout_s", 30))
        self.max_chars = int(cfg.get("max_chars", 200))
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

    def interpret(self, text: str) -> dict:
        """반환: {"intent", "fruit"|None, "position"|None, "elapsed_s"}."""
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
                out = self.cli.run(self.build_args(), text, cwd=cwd, timeout_s=self.timeout_s)
            except ClaudeCliError as exc:
                raise VoiceError(str(exc)) from exc
        return {**self._check(out.get("structured_output")), "elapsed_s": round(time.monotonic() - started, 2)}

    def _check(self, data) -> dict:
        """형식을 믿지 않고 다시 확인한다. 어긋난 값은 버린다."""
        if not isinstance(data, dict) or data.get("intent") not in INTENTS:
            raise VoiceError("해석 결과 형식 오류")
        fruit, position = data.get("fruit"), data.get("position")
        return {
            "intent": data["intent"],
            "fruit": fruit if fruit in self.fruits else None,
            "position": position if position in POSITIONS else None,
        }
