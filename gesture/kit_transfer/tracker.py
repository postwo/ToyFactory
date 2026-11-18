"""키트박스 전달 추적 (계획안 4장 '전달 감지 규칙').

    키트박스 구역에서 박스를 0.5초 이상 쥔 손이
    5초 안에 LIMO 적재 구역으로 옮겨 박스를 놓고 손을 떼면 HANDED_OVER.
    빈손, 구역 밖에 놓기, 5초 초과는 CANCELLED.

카메라도 MediaPipe 도 직접 쓰지 않는다. (시각, 손 목록, 화면 상태)만 받으므로
합성 데이터로 규칙 전체를 시험할 수 있다.
"""
import logging
from enum import Enum, auto

from .config import TransferConfig
from .events import CancelReason, KitEvent, KitEventType
from .observations import SceneObservation, largest
from .zones import KIT_BOX, LIMO_LOAD

log = logging.getLogger(__name__)


class TransferState(Enum):
    IDLE = auto()       # 대기
    GRIPPING = auto()   # 키트박스 구역에서 쥔 손 감지, 0.5초 채우는 중
    CARRYING = auto()   # 집은 것으로 확정, 옮기는 중 (제한 시간 돈다)


class TransferTracker:
    """전달 동작 하나를 따라가며 KitEvent 를 낸다.

    `armed` 가 False 면 아무것도 보지 않는다. 셀이 KIT_READY 일 때만 켜라는 뜻이다.
    KIT_READY 전의 전달 동작은 무시한다 (계획안 9장).
    """

    def __init__(self, zones, config=None):
        self.zones = zones
        self.config = config or TransferConfig()
        self._armed = False
        self.reset()

    # ---- 상태 ----

    def reset(self):
        self._state = TransferState.IDLE
        self._grip_start = None
        self._carry_start = None
        self._released_since = None
        self._last_hold = None     # (x, y, zone) 마지막으로 본 '쥔 손'

    @property
    def state(self):
        return self._state

    @property
    def armed(self):
        return self._armed

    def set_armed(self, armed):
        """셀이 KIT_READY 로 바뀌면 True, 아니면 False."""
        armed = bool(armed)
        if armed != self._armed:
            self._armed = armed
            self.reset()

    # ---- 한 프레임 ----

    def update(self, t, hands, scene=None):
        """프레임 하나를 넣는다. 확정된 이벤트가 있으면 KitEvent, 없으면 None."""
        scene = scene or SceneObservation()
        if not self._armed:
            return None

        hand = largest(hands or [])
        zone = self.zones.which(hand.x, hand.y) if hand else None
        holding = bool(hand and hand.holding)

        if holding:
            self._last_hold = (hand.x, hand.y, zone)
            self._released_since = None
        elif self._released_since is None:
            self._released_since = t

        if self._state is TransferState.IDLE:
            if holding and zone == KIT_BOX:
                self._state = TransferState.GRIPPING
                self._grip_start = t
            return None

        if self._state is TransferState.GRIPPING:
            # 0.5초를 채우기 전에 놓거나 구역을 벗어나면 없던 일로 한다.
            # 아직 '집었다'고 보지 않았으므로 취소 이벤트도 내지 않는다.
            if not holding or zone != KIT_BOX:
                self.reset()
            elif t - self._grip_start >= self.config.grip_hold_seconds:
                self._state = TransferState.CARRYING
                self._carry_start = t
                log.debug("집음 확정 t=%.2f", t)
            return None

        # CARRYING
        if t - self._carry_start > self.config.transfer_timeout_seconds:
            return self._finish(t, CancelReason.TIMEOUT)

        if holding:
            return None

        # 한두 프레임 끊긴 것과 실제로 놓은 것을 가른다
        if self._released_since is None:
            return None
        if t - self._released_since < self.config.release_grace_seconds:
            return None

        drop_zone = self._last_hold[2] if self._last_hold else None
        if drop_zone != LIMO_LOAD:
            return self._finish(t, CancelReason.OUT_OF_ZONE)
        if scene.box_in_kit_zone:
            # 손은 쥔 모양이었는데 박스가 키트박스 구역에 그대로 있다 = 빈손이었다
            return self._finish(t, CancelReason.NO_OBJECT)
        return self._finish(t, None)

    # ---- 내부 ----

    def _finish(self, t, reason):
        self.reset()
        if reason is None:
            return KitEvent(t, KitEventType.HANDED_OVER)
        return KitEvent(t, KitEventType.CANCELLED, reason)
