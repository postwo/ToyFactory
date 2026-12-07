"""주문 진행을 대시보드가 읽는 /state_event 사건(JSON)으로 바꾼다. ROS 와 무관한 순수 함수.

약속(dashboard/src/features/process/domain/events.ts): {"code": "...", "fruit": "...", ...}. code 만 필수.
메인 서버의 주문은 LIMO 도착부터라 여기서는 뚜껑 열기부터의 사건만 만든다. 주행·도착(ARRIVED)은 LIMO
상태 머신이, 시작·카드·키팅·패킹은 키팅 도구가 보낸다. DONE 은 전체가 끝난 것을 아는 쪽이 보낸다.
"""
from typing import Any

OPEN_LID, SCAN, INSERT = 'open_lid', 'scan', 'insert_skewer'


def event(code: str, **values: Any) -> dict[str, Any]:
    """값이 없는(None) 항목은 보내지 않는다. 대시보드가 0 과 '모름'을 구분해야 한다."""
    return {'code': code, **{key: value for key, value in values.items() if value is not None}}


def _fruit_number(plan: list, step) -> int:
    """몇 번째 과일인지(1 부터). 단계 id 는 '2:blue:pick' 꼴이다."""
    return int(step.id.split(':', 1)[0])


def step_started(plan: list, step) -> list[dict[str, Any]]:
    if step.skill == INSERT and _fruit_number(plan, step) == 1:
        return [event('SKEWERING')]
    return []


def step_succeeded(plan: list, step, recovered: bool = False) -> list[dict[str, Any]]:
    """recovered: 이 단계가 앞서 실패를 알린 뒤에 성공했으면 True"""
    if step.skill == SCAN and recovered:
        return [event('MATCH_OK', fruit=step.target)]
    if step.skill == OPEN_LID:
        return [event('LID_OPEN')]
    if step.skill == INSERT:
        done = [event('ITEM_SKEWERED', fruit=step.target)]
        last = [s for s in plan if s.skill == INSERT][-1]
        return done + ([event('ALL_SKEWERED')] if step.id == last.id else [])
    return []


def step_failed(plan: list, step) -> list[dict[str, Any]] | None:
    """자동 재시도까지 실패했을 때. 대시보드에 따로 알릴 실패가 아니면 None (일시정지로 알린다)."""
    if step.skill == SCAN:
        return [event('MATCH_FAIL', fruit=step.target, item_no=_fruit_number(plan, step))]
    return None


def paused(estop: bool) -> list[dict[str, Any]]:
    return [event('ESTOP_BUTTON' if estop else 'OPERATOR_PAUSE')]


def resumed() -> list[dict[str, Any]]:
    return [event('OPERATOR_RESUME')]
