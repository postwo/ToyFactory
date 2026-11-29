"""키팅 Python 코드가 FR5 실행 로그(runs/<실행>/fr5_log/)에 쓰는 창구. 실제 기록은 analysis/fr5_run.py 가 한다.

실행 중(python3 -m analysis.fr5_run start kitting)이 아니면 아무것도 쓰지 않는다.
analysis 를 불러오지 못해도 키팅 동작은 그대로 하고 기록만 건너뛴다 (기록 때문에 팔 작업이 멈추면 안 된다).
"""
import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]   # ros/vision/kitting → 저장소 맨 위
TOOL = Path(sys.argv[0]).stem or "kitting"

try:
    if str(REPO) not in sys.path:
        sys.path.insert(0, str(REPO))
    from analysis import fr5_run as _R
except Exception as e:  # noqa: BLE001  기록이 안 될 뿐 키팅은 계속한다
    _R = None
    print(f"[기록] analysis.fr5_run 을 불러오지 못해 실행 로그를 남기지 않습니다: {e}", file=sys.stderr)

_item = None


def set_item(item) -> None:
    """이번 작업의 재료. 아래 기록과 C++ 도구 환경 변수(GLR_ITEM)에 붙는다."""
    global _item
    _item = item


def active() -> bool:
    return _R is not None and _R.current_run() is not None


def env(step=None, slot=None, attempt=None) -> dict:
    """C++ 도구를 부를 때 쓸 환경 변수. 실행 중이 아니어도 써도 된다 (도구가 무시한다)."""
    if _R is None:
        return dict(os.environ)
    return _R.step_env(step, _item, slot, attempt)


def _safe(fn, *args, **kw) -> None:
    if _R is None:
        return
    try:
        fn(*args, **kw)
    except Exception as e:  # noqa: BLE001
        print(f"[기록] 실행 로그를 쓰지 못했습니다: {e}", file=sys.stderr)


def event(step: str, **fields) -> None:
    fields.setdefault("item", _item)
    _safe(lambda: _R.log_event(step, TOOL, **fields))


def vision(kind: str, result, **fields) -> None:
    fields.setdefault("item", _item)
    _safe(lambda: _R.log_vision(kind, TOOL, result, **fields))
