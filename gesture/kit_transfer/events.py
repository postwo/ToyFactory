"""전달 추적이 내는 이벤트. ROS 쪽 KitEvent.msg 와 값을 맞춘다."""
from dataclasses import dataclass
from enum import IntEnum


class KitEventType(IntEnum):
    """계획안 부록 A의 KitEvent.event 값."""

    HANDED_OVER = 0
    CANCELLED = 1


class CancelReason(IntEnum):
    """취소 사유. 계획안 9장 '전달' 표와 같다."""

    NONE = 0
    NO_OBJECT = 1     # 빈손: 키트박스 구역에 박스가 그대로 있음
    OUT_OF_ZONE = 2   # LIMO 적재 구역 밖에서 손을 뗌
    TIMEOUT = 3       # 제한 시간 초과


@dataclass(frozen=True)
class KitEvent:
    """`/kit_event` 로 나갈 내용."""

    stamp: float
    event: KitEventType
    reason: CancelReason = CancelReason.NONE

    @property
    def handed_over(self):
        return self.event is KitEventType.HANDED_OVER

    def __str__(self):
        if self.handed_over:
            return "HANDED_OVER"
        return "CANCELLED({})".format(self.reason.name)
