"""대시보드 Claude Code 탭 질문 (POST /chat). 읽기 전용.

저장된 실행 하나(runs/<run>/results/analysis.json)에 대해 Claude Code(claude -p)에 묻는다.
- 저장소 폴더에서 실행하고 Read·Grep·Glob 만 허용한다. 파일을 고치거나 명령을 실행하지 않는다.
  .env 같은 비밀값 파일은 읽지 못하게 막는다.
- 첫 질문에만 실행 요약과 분석 결과를 같이 넘기고, 다음 질문은 같은 세션을 이어간다(--resume).
- "고쳐줘" 같은 요청에는 수정 계획만 글로 답한다. 실제 수정은 아직 지원하지 않는다(2단계).
- ANTHROPIC_API_KEY 를 지우고 실행해 API 요금 없이 구독으로만 쓴다.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from app.runs import get_run

SESSION_RE = re.compile(r"^[0-9a-fA-F-]{8,64}$")
FIX_REQUEST = re.compile(r"고쳐|수정|바꿔|fix", re.IGNORECASE)
MAX_MESSAGE_CHARS = 4000

SYSTEM_PROMPT = (
    "너는 로봇(FR5 로봇팔 키팅·카드 인식·YOLO 재료 인식, LIMO) 실행 실패를 함께 살피는 분석 도우미다. "
    "읽기 전용이다: 파일을 고치거나 명령을 실행하지 않는다. 필요하면 저장소 코드와 설정을 읽어 근거를 찾는다. "
    "실행 요약과 분석 결과에 있는 값, 직접 읽은 파일 내용만 근거로 삼고, 없는 수치는 지어내지 않는다. "
    "코드 수정을 요청받으면 고치지 말고 수정 계획만 쓴다: 바꿀 파일과 위치, 바꿀 내용(전후 값), 이유, 확인 방법. "
    "한국어로 짧게 마크다운으로 답한다."
)
READ_TOOLS = "Read,Grep,Glob"
# 비밀값 파일은 읽지 못하게 한다
DENY = "Read(**/.env),Read(**/.env.*),Read(**/*.pem),Read(**/*.key)"


class ChatError(RuntimeError):
    pass


def first_prompt(run: dict, message: str) -> str:
    context = {"run": run["name"], "robot": run["robot"], "summary": run["summary"], "analysis": run["analysis"]}
    parts = [
        "아래는 저장된 실행의 로그 요약과 분석 결과다. 이걸 바탕으로 질문에 답하라.",
        "```json", json.dumps(context, ensure_ascii=False, indent=1), "```",
    ]
    if run.get("fix_md"):
        parts += ["이 실행의 코드 수정 기록(results/fix.md):", run["fix_md"]]
    parts += ["", "## 질문", message]
    return "\n".join(parts)


class ClaudeChat:
    def __init__(self, cfg: dict, repo_root: Path, runs_dir: Path, runner=subprocess.run):
        self.command = cfg.get("command", "claude")
        self.model = cfg.get("model") or ""
        self.timeout_s = float(cfg.get("chat_timeout_s", cfg.get("timeout_s", 300)))
        self.enabled = bool(cfg.get("enabled"))
        self.repo_root = repo_root
        self.runs_dir = runs_dir
        self._run = runner   # 시험에서 가짜 claude 를 끼운다

    def available(self) -> bool:
        return self.enabled and shutil.which(self.command) is not None

    def build_args(self, session_id: str | None) -> list[str]:
        args = [
            self.command, "-p",
            "--tools", READ_TOOLS,
            "--allowedTools", READ_TOOLS,
            "--disallowedTools", DENY,
            "--strict-mcp-config",
            "--setting-sources", "",
            "--disable-slash-commands",
            "--output-format", "json",
            "--append-system-prompt", SYSTEM_PROMPT,
        ]
        if session_id:
            args += ["--resume", session_id]
        if self.model:
            args += ["--model", self.model]
        return args

    def ask(self, run_name: str, message: str, session_id: str | None) -> dict:
        """반환: {"session": str, "md": str, "plan": False}. 실행이 없으면 app.runs.RunNotFound."""
        message = message.strip()
        if not message:
            raise ChatError("질문이 비어 있음")
        if len(message) > MAX_MESSAGE_CHARS:
            raise ChatError(f"질문이 {len(message)}자로 한도 {MAX_MESSAGE_CHARS}자를 넘음")
        if session_id and not SESSION_RE.match(session_id):
            raise ChatError("세션 id 형식 오류")
        if not self.available():
            raise ChatError("Claude Code 를 쓸 수 없음 (설치·설정 확인)")

        run = get_run(self.runs_dir, run_name)
        prompt = message if session_id else first_prompt(run, message)
        if FIX_REQUEST.search(message):
            prompt += "\n\n(수정 요청이다. 파일은 고치지 말고 수정 계획만 써라.)"

        env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
        try:
            proc = self._run(self.build_args(session_id), input=prompt, capture_output=True, text=True,
                             timeout=self.timeout_s, cwd=self.repo_root, env=env)
        except subprocess.TimeoutExpired as exc:
            raise ChatError(f"시간 초과 ({self.timeout_s:.0f}s)") from exc
        except OSError as exc:
            raise ChatError(f"실행 실패: {exc}") from exc
        if proc.returncode != 0:
            raise ChatError(f"종료 코드 {proc.returncode}: {(proc.stderr or proc.stdout)[-300:]}")
        try:
            out = json.loads(proc.stdout)
        except json.JSONDecodeError as exc:
            raise ChatError(f"출력 해석 실패: {exc}") from exc
        if out.get("is_error") or out.get("subtype") != "success":
            raise ChatError(f"오류 응답: {out.get('subtype')} {str(out.get('result'))[:300]}")
        # 2단계(수정) 전까지는 승인 버튼을 띄우지 않는다
        return {"session": out.get("session_id") or session_id, "md": str(out.get("result", "")), "plan": False}
