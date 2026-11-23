"""Claude Code(claude -p) 2차 분석.

Ollama 에 보낸 프롬프트를 그대로 표준 입력으로 넘긴다.
- 도구 없음(--tools ""), MCP·설정 파일·슬래시 명령 끔, 세션 저장 안 함
- 빈 임시 폴더에서 실행해 저장소의 CLAUDE.md 를 읽지 않는다
- ANTHROPIC_API_KEY 를 지우고 실행해 API 요금 없이 구독으로만 쓴다
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile

from app.schemas import RESULT_SCHEMA
from app.validate import validate_result

SYSTEM_PROMPT = (
    "너는 로봇 시험 로그의 실패 원인을 분석하는 보조 분석가다. "
    "사용자가 준 요약만 근거로 판단하고, 요약에 없는 수치를 지어내지 않는다. "
    "정해진 JSON 형식으로만 답한다."
)


class ClaudeCodeError(RuntimeError):
    pass


class ClaudeCodeClient:
    def __init__(self, cfg: dict, runner=subprocess.run):
        self.command = cfg.get("command", "claude")
        self.model = cfg.get("model") or ""
        self.timeout_s = float(cfg.get("timeout_s", 300))
        self._run = runner   # 시험에서 가짜 claude 를 끼운다

    def available(self) -> bool:
        return shutil.which(self.command) is not None

    def build_args(self) -> list[str]:
        args = [
            self.command, "-p",
            "--tools", "",
            "--strict-mcp-config",
            "--setting-sources", "",
            "--disable-slash-commands",
            "--no-session-persistence",
            "--output-format", "json",
            "--system-prompt", SYSTEM_PROMPT,
            "--json-schema", json.dumps(RESULT_SCHEMA),
        ]
        if self.model:
            args += ["--model", self.model]
        return args

    def analyze(self, prompt: str) -> dict:
        env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
        with tempfile.TemporaryDirectory(prefix="glr_ai_claude_") as cwd:
            try:
                proc = self._run(self.build_args(), input=prompt, capture_output=True,
                                 text=True, timeout=self.timeout_s, cwd=cwd, env=env)
            except subprocess.TimeoutExpired as exc:
                raise ClaudeCodeError(f"시간 초과 ({self.timeout_s:.0f}s)") from exc
            except OSError as exc:
                raise ClaudeCodeError(f"실행 실패: {exc}") from exc
        if proc.returncode != 0:
            raise ClaudeCodeError(f"종료 코드 {proc.returncode}: {(proc.stderr or proc.stdout)[-300:]}")
        try:
            out = json.loads(proc.stdout)
        except json.JSONDecodeError as exc:
            raise ClaudeCodeError(f"출력 해석 실패: {exc}") from exc
        if out.get("is_error") or out.get("subtype") != "success":
            raise ClaudeCodeError(f"오류 응답: {out.get('subtype')} {str(out.get('result'))[:300]}")
        structured = out.get("structured_output")
        if structured is None:
            raise ClaudeCodeError("structured_output 없음")
        try:
            return validate_result(structured)
        except ValueError as exc:
            raise ClaudeCodeError(f"형식 오류: {exc}") from exc
