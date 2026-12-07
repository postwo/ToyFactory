"""키팅 스크립트가 부른 쪽에 결과를 넘기는 한 줄 (사람이 읽는 출력 문구를 정규식으로 읽지 않게 한다).

하위 스크립트(pick_item·orient_check·run_kitting)는 끝날 때 한 번
    @@RESULT {"ok": true, ...}
를 찍는다. 부른 쪽(run_kitting·process_launcher)은 parse() 로 마지막 결과 줄만 읽는다.
  - 줄 맨 앞이 PREFIX 일 때만 결과로 본다. run_kitting 은 하위 출력을 들여 써서 보여 주므로(stream),
    run_kitting 출력을 읽는 실행기는 하위 스크립트의 결과 줄을 run_kitting 의 결과로 잘못 읽지 않는다.
  - 멈췄으면 {"ok": false, "code": "<원인 코드>", "reason": "<사람이 읽는 이유>"}.
  - 결과 줄이 없으면 (오래된 스크립트, 강제 종료) None.
2026-12-02: 출력 문구("집기 xy (", "[2.x] 확인 자세", "[멈춤] … (원인 코드 X)") 를 읽던 것을 이것으로 바꿨다.
"""
from __future__ import annotations

import json
from typing import Optional

PREFIX = "@@RESULT "


def line(data: dict) -> str:
    return PREFIX + json.dumps(data, ensure_ascii=False, default=float)


def emit(data: dict) -> None:
    print(line(data), flush=True)


def parse(out: str) -> Optional[dict]:
    """출력에서 마지막 결과 줄. 없거나 깨졌으면 None."""
    for text in reversed(out.splitlines()):
        if text.startswith(PREFIX):
            try:
                data = json.loads(text[len(PREFIX):])
            except ValueError:
                return None
            return data if isinstance(data, dict) else None
    return None


def failure(e: BaseException) -> dict:
    """멈춘 예외 → 실패 결과. Stop 이면 그 원인 코드, 그 밖은 UNEXPECTED_EXIT / UNEXPECTED_ERROR."""
    code = getattr(e, "code", None)
    if isinstance(code, str) and not isinstance(e, SystemExit):         # arm.Stop
        return {"ok": False, "code": code, "reason": str(e)}
    if isinstance(e, SystemExit):
        reason = str(e.code) if e.code not in (None, 1) else "하위 단계가 종료했습니다"
        return {"ok": False, "code": "UNEXPECTED_EXIT", "reason": reason}
    return {"ok": False, "code": "UNEXPECTED_ERROR", "reason": f"예상하지 못한 오류 {type(e).__name__}: {e}"}
