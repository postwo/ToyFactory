"""Claude Code(claude -p) 를 안전한 기본값으로 실행하는 공통 부분.

- ANTHROPIC_API_KEY 를 지우고 실행해 API 요금 없이 구독으로만 쓴다
- MCP·설정 파일·슬래시 명령을 끈다. 도구·프롬프트 같은 나머지 인자는 부르는 쪽이 정한다
- --output-format json 의 결과 봉투를 확인해 돌려준다
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess

BASE_ARGS = ("-p", "--strict-mcp-config", "--setting-sources", "", "--disable-slash-commands",
             "--output-format", "json")


class ClaudeCliError(RuntimeError):
    pass


class ClaudeCli:
    def __init__(self, command: str = "claude", runner=subprocess.run):
        self.command = command
        self._run = runner   # 시험에서 가짜 claude 를 끼운다

    def available(self) -> bool:
        return shutil.which(self.command) is not None

    def run(self, args: list[str], prompt: str, *, cwd, timeout_s: float) -> dict:
        env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
        try:
            proc = self._run([self.command, *BASE_ARGS, *args], input=prompt, capture_output=True, text=True,
                             timeout=timeout_s, cwd=cwd, env=env)
        except subprocess.TimeoutExpired as exc:
            raise ClaudeCliError(f"시간 초과 ({timeout_s:.0f}s)") from exc
        except OSError as exc:
            raise ClaudeCliError(f"실행 실패: {exc}") from exc
        if proc.returncode != 0:
            raise ClaudeCliError(f"종료 코드 {proc.returncode}: {(proc.stderr or proc.stdout)[-300:]}")
        try:
            out = json.loads(proc.stdout)
        except json.JSONDecodeError as exc:
            raise ClaudeCliError(f"출력 해석 실패: {exc}") from exc
        if out.get("is_error") or out.get("subtype") != "success":
            raise ClaudeCliError(f"오류 응답: {out.get('subtype')} {str(out.get('result'))[:300]}")
        return out
