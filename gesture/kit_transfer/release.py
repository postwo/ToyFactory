"""손을 놓는 동작으로 적재 판정 (화각을 LIMO 위로 좁힌 판).

2026-11-19 회의: 웹캠이 멀어 손 모양이 잘 안 잡혔다. 화각을 좁혀 LIMO 위만 보이게 하고,
MediaPipe 손 관절의 '움직임'으로 박스를 놓는 순간을 잡기로 했다.

예전 방식(tracker.py)은 한 프레임의 손 모양으로 '박스 든 손 / 빈손'을 분류했는데,
쥔 정도는 사람·박스 잡는 법·구도마다 달라서 절댓값 하나로 가를 수 없었다.
여기서는 절댓값이 아니라 **변화**를 본다.

    손가락 굽힘(curl) = 검지~새끼 12개 관절 굽힘 각도의 평균. 0 = 쫙 편 손, 1 = 완전히 꺾임.

    1. 쥠    : 굽힘이 grip_curl 이상으로 grip_hold_seconds 이어진다 (박스를 쥐고 들어옴)
    2. 펴는 중: 쥔 동안의 최대 굽힘보다 open_delta 이상 펴진다
    3. 놓음  : 펴진 상태가 release_hold_seconds 이어지거나, 편 채로 손이 화면 밖으로 빠진다
               → HANDED_OVER

    쥔 채로 손이 화면 밖으로 나가면 (안 놓고 가져감)  → CANCELLED(OUT_OF_ZONE)
    쥔 뒤 timeout_seconds 안에 놓지 않으면              → CANCELLED(TIMEOUT)

화면 전체가 LIMO 적재 구역이라는 전제다. 구역 판정은 하지 않는다.

한계: 손 움직임만 보므로, 빈손으로 주먹을 쥐고 들어와 펴도 HANDED_OVER 가 나온다.
"빈 LIMO 출발 0회"(M1)를 구조로 막으려면 LIMO 위 박스 유무(box_presence.py) 같은
다른 근거를 함께 써야 한다.

MediaPipe 를 import 하지 않는다. world 좌표 (21, 3) 만 받으므로 합성 손으로 전부 시험할 수 있다.
"""
import logging
from dataclasses import dataclass
from enum import Enum, auto

import numpy as np

from .events import CancelReason, KitEvent, KitEventType

log = logging.getLogger(__name__)

WRIST = 0
# 검지, 중지, 약지, 새끼 (엄지는 박스 잡는 법에 따라 제각각이라 뺀다)
FOUR_FINGERS = ((5, 6, 7, 8), (9, 10, 11, 12), (13, 14, 15, 16), (17, 18, 19, 20))
_EPS = 1e-9


def finger_curl(world):
    """손가락 굽힘 0~1. 검지~새끼 손가락마다 관절 3개, 모두 12개 각도의 평균.

    world 좌표(미터, 손 중심 기준)로 재므로 손이 화면에서 크든 작든, 기울든 같은 값이 나온다.
    """
    p = np.asarray(world, dtype=np.float64).reshape(21, 3)
    angles = []
    for finger in FOUR_FINGERS:
        seg = np.diff(p[[WRIST, *finger]], axis=0)      # 마디 4개
        a, b = seg[:-1], seg[1:]
        cos = (a * b).sum(1) / (np.linalg.norm(a, axis=1) * np.linalg.norm(b, axis=1) + _EPS)
        angles.append(np.arccos(np.clip(cos, -1.0, 1.0)) / np.pi)
    return float(np.mean(angles))


@dataclass(frozen=True)
class ReleaseConfig:
    """놓기 판정 임계값. 실제 영상으로 다시 맞춰야 하는 값들이다 (kit_release_live.py --log)."""

    # 이 이상 굽으면 '쥔 손'. 박스를 쥔 손은 주먹보다 덜 굽으므로 낮게 잡는다.
    grip_curl: float = 0.28
    grip_hold_seconds: float = 0.3      # 지나가는 손을 거른다
    # 쥔 동안의 최대 굽힘보다 이만큼 펴지면 '펴는 중'. MediaPipe 떨림(±0.03 정도)보다 넉넉히 크게.
    open_delta: float = 0.12
    release_hold_seconds: float = 0.2   # 펴진 상태가 이만큼 이어지면 놓은 것
    timeout_seconds: float = 5.0        # 쥔 뒤 이 시간 안에 놓아야 한다
    # 쥔 채로 손이 안 보일 때, 이만큼 안 돌아오면 가져간 것으로 본다.
    # 박스에 손가락이 가려 검출이 잠깐 끊기는 일이 흔하므로 길게 잡는다.
    lost_grace_seconds: float = 0.6
    smoothing: float = 0.5              # 굽힘 지수 이동 평균 가중치 (1 이면 거르지 않음)

    def __post_init__(self):
        for name in ("grip_hold_seconds", "release_hold_seconds", "lost_grace_seconds"):
            if getattr(self, name) < 0:
                raise ValueError("{} 는 0 이상이어야 합니다.".format(name))
        if not 0 < self.grip_curl < 1:
            raise ValueError("grip_curl 은 0~1 사이여야 합니다.")
        if not 0 < self.open_delta < self.grip_curl:
            raise ValueError("open_delta 는 0 초과, grip_curl 미만이어야 합니다.")
        if self.timeout_seconds <= self.grip_hold_seconds:
            raise ValueError("timeout_seconds 가 grip_hold_seconds 보다 커야 합니다.")
        if not 0 < self.smoothing <= 1:
            raise ValueError("smoothing 은 0 초과 1 이하여야 합니다.")


class ReleaseState(Enum):
    IDLE = auto()       # 쥔 손이 아직 없음
    GRIPPING = auto()   # 쥔 손이 LIMO 위에 있음 (제한 시간 돈다)
    OPENING = auto()    # 손가락을 펴는 중


def _largest(hands):
    """손이 둘 이상이면 화면에 가장 크게 보이는 손 (계획안 9장)."""
    return max(hands, key=lambda h: getattr(h, "bbox_area", 0.0), default=None)


class ReleaseTracker:
    """손 관절 움직임으로 놓는 순간을 잡아 KitEvent 를 낸다.

        tracker = ReleaseTracker()
        tracker.set_armed(True)                       # 셀이 KIT_READY 일 때만
        event = tracker.update(t, detector.detect(image, t))

    hands 의 원소는 `.world` (21, 3) 를 가진 것이면 된다 (hand_gesture.detector.Hand).
    """

    def __init__(self, config=None):
        self.config = config or ReleaseConfig()
        self._armed = False
        self.reset()

    # ---- 상태 ----

    def reset(self):
        self._state = ReleaseState.IDLE
        self._curl = None           # 거른 굽힘 (손이 없으면 None)
        self._grip_since = None     # 굽힘이 grip_curl 을 넘기 시작한 시각
        self._grip_start = None     # 쥠이 확정된 시각 (제한 시간 기준)
        self._peak = 0.0            # 쥔 동안의 최대 굽힘
        self._open_since = None
        self._lost_since = None
        self._wait_clear = False    # 이벤트를 낸 뒤, 손이 한 번 빠질 때까지 다시 세지 않음

    @property
    def state(self):
        return self._state

    @property
    def curl(self):
        """화면 표시·튜닝용. 지금의 거른 굽힘, 손이 없으면 None."""
        return self._curl

    @property
    def peak(self):
        return self._peak

    @property
    def armed(self):
        return self._armed

    def set_armed(self, armed):
        """셀이 KIT_READY 로 바뀌면 True, 아니면 False. 바뀔 때마다 처음부터 다시 센다."""
        armed = bool(armed)
        if armed != self._armed:
            self._armed = armed
            self.reset()

    # ---- 한 프레임 ----

    def update(self, t, hands):
        """프레임 하나를 넣는다. 확정된 이벤트가 있으면 KitEvent, 없으면 None."""
        if not self._armed:
            return None
        hand = _largest(hands or [])
        self._measure(hand)

        if self._wait_clear:
            if hand is None:
                self._wait_clear = False
            return None
        if self._state is ReleaseState.IDLE:
            return self._idle(t)
        if t - self._grip_start > self.config.timeout_seconds:
            return self._finish(t, CancelReason.TIMEOUT)
        if self._state is ReleaseState.GRIPPING:
            return self._gripping(t)
        return self._opening(t)

    # ---- 상태별 ----

    def _measure(self, hand):
        if hand is None:
            self._curl = None
            return
        raw = finger_curl(hand.world)
        a = self.config.smoothing
        self._curl = raw if self._curl is None else a * raw + (1 - a) * self._curl

    def _idle(self, t):
        c = self.config
        if self._curl is None or self._curl < c.grip_curl:
            self._grip_since = None
            return None
        if self._grip_since is None:
            self._grip_since = t
        if t - self._grip_since >= c.grip_hold_seconds:
            self._state = ReleaseState.GRIPPING
            self._grip_start = self._grip_since
            self._peak = self._curl
            self._lost_since = None
            log.debug("쥠 t=%.2f curl=%.2f", t, self._curl)
        return None

    def _gripping(self, t):
        c = self.config
        if self._curl is None:
            # 쥔 채로 안 보인다. 가려진 것일 수 있으니 조금 기다린다.
            if self._lost_since is None:
                self._lost_since = t
            if t - self._lost_since >= c.lost_grace_seconds:
                return self._finish(t, CancelReason.OUT_OF_ZONE)
            return None
        self._lost_since = None
        self._peak = max(self._peak, self._curl)
        if self._curl <= self._peak - c.open_delta:
            self._state = ReleaseState.OPENING
            self._open_since = t
            log.debug("펴는 중 t=%.2f curl=%.2f peak=%.2f", t, self._curl, self._peak)
        return None

    def _opening(self, t):
        c = self.config
        if self._curl is None:
            # 펴고 나서 손이 빠졌다. 놓고 간 것이다.
            return self._finish(t, None)
        if self._curl > self._peak - c.open_delta / 2:
            # 다시 쥐었다 (고쳐 잡기). 절반만 돌아와도 되돌려 떨림에 왔다 갔다 하지 않게 한다.
            self._state = ReleaseState.GRIPPING
            self._open_since = None
            return None
        if t - self._open_since >= c.release_hold_seconds:
            return self._finish(t, None)
        return None

    # ---- 내부 ----

    def _finish(self, t, reason):
        hand_visible = self._curl is not None
        curl = self._curl
        self.reset()
        self._curl = curl
        self._wait_clear = hand_visible
        if reason is None:
            log.info("HANDED_OVER t=%.2f", t)
            return KitEvent(t, KitEventType.HANDED_OVER)
        log.info("CANCELLED(%s) t=%.2f", reason.name, t)
        return KitEvent(t, KitEventType.CANCELLED, reason)
