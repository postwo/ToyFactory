"""키트박스 전달 추적.

계획안 4장은 '박스를 쥔 손'을 보고 판정하라고 썼지만, 2026-11-19 측정 결과
손 모양만으로는 빈손과 박스 든 손을 가를 수 없다는 것이 분명해져 판정 기준을 뒤집었다.

    예전: 손이 쥔 모양인가로 집었는지 판단하고, 박스 유무는 마지막에 거부권으로만 썼다.
    지금: 박스가 키트박스 구역을 떠났는가로 집었는지 판단하고, 손은 '어디에 있는가'만 준다.

이렇게 두면 빈손을 박스 든 손으로 오인해 빈 LIMO 를 출발시키는 일(M1 의 0회 조건)이
확률이 아니라 구조로 막힌다. 박스가 그대로 있으면 HANDED_OVER 가 나올 길 자체가 없다.

    키트박스 구역에 손이 0.3초 이상 머물렀다가 나간 뒤 박스가 없어졌으면 '집었다'.
    5초 안에 LIMO 적재 구역에서 손을 떼면 HANDED_OVER.
    구역 밖에 놓기, 5초 초과, 도로 갖다 놓기는 CANCELLED.
    박스가 떠난 적이 없으면 전달은 성립하지 않는다 (LIMO 까지 갔으면 NO_OBJECT 로 알려 준다).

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
    REACHING = auto()   # 키트박스 구역에 손이 들어와 머무는 중
    CARRYING = auto()   # 손이 구역을 나감, 옮기는 중 (제한 시간 돈다)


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
        self._reach_start = None    # 키트박스 구역에 손이 들어온 시각
        self._left_kit_at = None    # 그 손이 구역을 나간 시각
        self._carry_start = None
        self._release_since = None  # 적재 구역에서 손이 빠지기 시작한 시각
        self._lost_since = None     # 손이 안 보이기 시작한 시각
        self._reached_limo = False  # 옮기는 동안 LIMO 적재 구역에 닿았는가
        self._took_box = False      # 박스가 실제로 키트박스 구역을 떠났는가

    @property
    def state(self):
        return self._state

    @property
    def took_box(self):
        """지금 따라가는 손이 박스를 실제로 들고 있는가 (박스 유무로 판단한 값)."""
        return self._took_box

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
        in_kit = zone == KIT_BOX
        box_there = scene.box_in_kit_zone

        if self._state is TransferState.IDLE:
            return self._idle(t, in_kit, box_there)
        if self._state is TransferState.REACHING:
            return self._reaching(t, in_kit, box_there)
        return self._carrying(t, hand, zone, box_there)

    # ---- 상태별 ----

    def _idle(self, t, in_kit, box_there):
        if not in_kit:
            self._reach_start = None
        elif self._reach_start is None:
            # 박스가 있을 때 들어온 손만 센다. 빈 구역에 손을 넣는 것은 전달의 시작이 아니다.
            if box_there:
                self._reach_start = t
        elif t - self._reach_start >= self.config.reach_hold_seconds:
            self._state = TransferState.REACHING
            self._left_kit_at = None
            log.debug("집으러 들어옴 t=%.2f", t)
        return None

    def _reaching(self, t, in_kit, box_there):
        if in_kit:
            self._left_kit_at = None    # 아직 구역 안이다
            return None
        if self._left_kit_at is None:
            self._left_kit_at = t
        if not box_there:
            # 손이 나가고 박스가 없어졌다. 이 손이 집어 간 것이다.
            self._begin_carry(t, took_box=True)
        elif t - self._left_kit_at >= self.config.pickup_window_seconds:
            # 손은 나갔는데 박스가 그대로다. 빈손으로 나간 것이다.
            # 그래도 LIMO 까지 가서 놓는 시늉을 하면 알려 줘야 하므로 따라는 간다.
            self._begin_carry(t, took_box=False)
        return None

    def _carrying(self, t, hand, zone, box_there):
        if self._took_box and box_there:
            # 박스가 키트박스 구역에 다시 나타났다 = 도로 갖다 놓았다
            return self._finish(t, CancelReason.NO_OBJECT)

        if t - self._carry_start > self.config.transfer_timeout_seconds:
            return self._finish(t, CancelReason.TIMEOUT)

        in_limo = zone == LIMO_LOAD
        if hand is not None and in_limo:
            self._reached_limo = True

        if self._reached_limo:
            # 적재 구역에 닿았다. 손이 거기서 빠지거나 비면 놓은 것이다.
            # hand.holding 은 여기서만 쓴다. 틀려도 전달을 조금 일찍 확정할 뿐,
            # 멀쩡한 전달을 취소로 돌리지는 않는다.
            letting_go = hand is None or not in_limo or not hand.holding
            if not letting_go:
                self._release_since = None
                return None
            if self._release_since is None:
                self._release_since = t
            if t - self._release_since < self.config.release_grace_seconds:
                return None
            return self._finish(t, None)

        # 아직 적재 구역에 닿지 않았다. 손이 보이는 동안은 옮기는 중으로 본다.
        # 쥔 모양인지 아닌지는 보지 않는다. 박스가 구역을 떠난 것은 이미 확인됐고,
        # 여기서 분류기를 믿으면 옮기는 도중에 취소가 튀어나온다.
        if hand is not None:
            self._lost_since = None
            return None
        if self._lost_since is None:
            self._lost_since = t
        if t - self._lost_since < self.config.lost_grace_seconds:
            return None
        return self._finish(t, CancelReason.OUT_OF_ZONE)

    # ---- 내부 ----

    def _begin_carry(self, t, took_box):
        self._state = TransferState.CARRYING
        # 제한 시간은 손이 키트박스 구역을 나간 때부터 센다
        self._carry_start = self._left_kit_at if self._left_kit_at is not None else t
        self._took_box = took_box
        self._release_since = None
        self._lost_since = None
        self._reached_limo = False
        log.debug("옮기는 중 t=%.2f (박스 집음=%s)", t, took_box)

    def _finish(self, t, reason):
        """reason 이 None 이면 전달 성립. 단 박스를 집은 적이 없으면 성립할 수 없다."""
        took = self._took_box
        self.reset()
        if not took:
            # 박스가 키트박스 구역을 떠난 적이 없다. HANDED_OVER 가 나올 길이 없다 (M1).
            if reason is None:
                # LIMO 적재 구역까지 가서 놓는 시늉을 했다 = 빈손 전달
                return KitEvent(t, KitEventType.CANCELLED, CancelReason.NO_OBJECT)
            return None     # 그 밖의 헛걸음은 조용히 넘긴다
        if reason is None:
            return KitEvent(t, KitEventType.HANDED_OVER)
        return KitEvent(t, KitEventType.CANCELLED, reason)
