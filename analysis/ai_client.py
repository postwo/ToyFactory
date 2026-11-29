"""AI 서버(server/ai_server) /analyze 호출. 주소·토큰은 환경변수로 받는다.

AI 서버가 Ollama 1차 분석, 넘김 조건이면 Claude Code 2차 분석, 둘 다 안 되면 규칙 기반 대체를 맡는다.
"""
from __future__ import annotations

import os

import requests

DEFAULT_URL = "http://127.0.0.1:8001"
# AI 서버 안에서 대기열(최대 300초) + Ollama 재시도 + Claude Code(최대 300초)까지 기다린다
TIMEOUT_S = 900


class AiServerError(RuntimeError):
    pass


def request_analysis(prompt: str, summary: dict, run_id: str, scenario: str,
                     *, url: str | None = None, token: str | None = None, evidence: list | None = None,
                     no_escalate: bool = False, force_claude: bool = False) -> dict:
    """AI 서버 응답(JSON) 을 돌려준다. 연결 실패나 오류 응답이면 AiServerError."""
    url = (url or os.environ.get("GLR_AI_URL", DEFAULT_URL)).rstrip("/")
    token = token or os.environ.get("GLR_AI_TOKEN", "")
    if not token:
        raise AiServerError("GLR_AI_TOKEN 환경변수가 설정되지 않음")
    try:
        resp = requests.post(
            f"{url}/analyze",
            json={"run_id": run_id, "scenario": scenario, "prompt": prompt, "summary": summary,
                  "evidence": evidence or [],   # 증거 사진 경로 [{path, caption}]. AI 서버가 읽어 Ollama·Claude 에 준다
                  "no_escalate": no_escalate,   # 시험: Claude 로 넘기지 않고 넘김 기록도 남기지 않는다
                  "force_claude": force_claude},  # 사람이 요청: Ollama 를 건너뛰고 Claude Code 로
            headers={"Authorization": f"Bearer {token}"},
            timeout=TIMEOUT_S,
        )
    except requests.RequestException as exc:
        raise AiServerError(f"AI 서버 연결 실패 ({url}): {exc}") from exc
    if resp.status_code != 200:
        raise AiServerError(f"AI 서버 오류 {resp.status_code}: {resp.text[:300]}")
    return resp.json()
