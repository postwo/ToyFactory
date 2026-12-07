"""손을 놓는 동작으로 적재 판정 (화각을 LIMO 위로 좁힌 판).

2026-11-19 회의: 웹캠이 멀어 손 모양이 잘 안 잡혔다. 화각을 좁혀 LIMO 위만 보이게 하고,
MediaPipe 손 관절의 '움직임'으로 박스를 놓는 순간을 잡기로 했다.

    손가락 굽힘(curl) = 검지~새끼 12개 관절 굽힘 각도의 평균. 0 = 쫙 편 손, 1 = 완전히 꺾임.

실카메라 로그에서 알게 된 것 (2026-11-19, 놓기·가져가기 번갈아 8회):
- 굽힘의 절댓값으로는 '쥔 손'을 가를 수 없다. 박스를 쥔 손이 시험마다 0.23~0.32 였다.
- '처음 바뀌는 방향'도 안 된다. 박스를 내려놓는 도중 손을 꽉 쥐어 0.35 까지 올랐다가 편다.
- LIMO 위에 손이 닿아 있을 때는 놓든 가져가든 굽힘이 0.25 안팎으로 같다.
  차이는 그 앞뒤에 있다.
  2026-11-20 에 로그 10회를 다시 재 보니 이 기준값은 0.239~0.272 (중앙 0.26) 으로,
  두 세션·두 사람에 걸쳐 폭이 0.033 밖에 안 됐다. 기준값이 흔들리지 않는 것이 이 방식이 되는 이유다.

                 내려올 때          LIMO 위     빠질 때
    놓기       : 박스 쥠 0.25~0.30   0.25       펴짐 0.09~0.20
    가져가기   : 편 손   0.05~0.17   0.25       더 쥠 0.30~0.39 (박스 무게)

그래서 손이 화면에 들어와서 나갈 때까지를 '방문' 하나로 모아 두었다가, 나갈 때 한 번 판정한다.

    1. 방문 앞뒤 settle_seconds 는 화면 가장자리 값이라 버린다.
    2. 손이 가장 낮게 내려간 높이에서 bottom_band 안쪽에 있던 구간을 'LIMO 위' 로 본다.
       그 앞이 '내려옴', 뒤가 '빠짐'.
    3. 기준 = LIMO 위 굽힘의 중앙값.
       기준 - 내려옴 중앙값 ≥ change_delta  → 가져가기 (편 손으로 와서 쥐었다)
       기준 - 빠짐 최솟값  ≥ change_delta  → 놓기     (최솟값: 편 뒤 빠지면서 힘이 풀려 다시 굽기도 한다)
       빠짐 최댓값 - 기준  ≥ change_delta  → 가져가기 (쥐고 들어 올렸다)
       위 순서대로 먼저 맞는 것. 아무것도 아니면 지나가기만 한 손이다.
    4. 놓기 → HANDED_OVER, 가져가기 → CANCELLED(OUT_OF_ZONE), 지나감 → 이벤트 없음.
       손이 lost_grace_seconds 넘게 안 보이면 나간 것이다.
    한 방문이 timeout_seconds 를 넘으면 그 자리에서 CANCELLED(TIMEOUT), 손이 나갈 때까지 더 보지 않는다.

화면 전체가 LIMO 적재 구역이라는 전제다. 구역 판정은 하지 않는다.
손 높이는 화면 비율 y (아래로 갈수록 큼) 다. 카메라가 LIMO 를 위에서 내려다본다는 전제다.

손 움직임만으로는 빈손으로 주먹을 쥐고 들어와 펴고 나가는 것을 가를 수 없다. 그래서 적재함에
박스가 실제로 올라왔는지를 함께 본다 (BoxPresence.limo_deck — 빈 적재함을 기준으로 찍어 박스가
'생긴' 것을 본다). 손 움직임은 '놓았다'를 **제안**할 뿐이고, 박스 유무가 **거부권**을 가진다.
적재함에 박스가 안 보이면 HANDED_OVER 가 나올 길이 없으므로, "빈손을 박스 든 손으로 오인 0회"(M1)가
손 판정 성능과 무관하게 지켜진다. 반대 방향으로는 쓰지 않는다 — 박스가 보인다고 해서 손 움직임이
'놓았다'가 아닌 것을 전달로 올리지는 않는다. 근거 하나가 막기만 하고 올리지는 못하게 두는 쪽이 안전하다.

한계:
- 판정은 손이 나간 뒤에 나온다 (나간 뒤 lost_grace_seconds).
- scene 을 주지 않으면(기본) 거부권 없이 손 움직임만으로 판정하므로 위 M1 보장이 없다.
  빈손으로 주먹을 쥐고 펴면 HANDED_OVER 가 난다. 실제 셀에서는 반드시 연결해야 한다.
- '가져감'(TAKEN) 에는 거부권을 걸지 않았다. 막아야 하는 것은 빈 LIMO 출발뿐이고,
  취소를 박스 유무로 또 거르면 취소가 늦어지거나 빠지기만 한다.

MediaPipe 를 import 하지 않는다. 손은 `.world` (21, 3) 와 `.center` (x, y) 만 있으면 되므로
합성 손으로 전부 시험할 수 있고, update_curl() 로 로그의 굽힘·높이를 그대로 다시 돌려 볼 수도 있다.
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
    """놓기 판정 임계값. 실제 영상으로 다시 맞춰야 하는 값들이다 (kit_release_live.py --log).

    2026-11-20 에 로그를 판정 코드로 다시 돌려 정했다 (방문 10회, 두 사람 손).
    판정을 낸 앞뒤 차이는 0.078~0.172, 판정이 안 난 1회는 0.028. 멈춘 손의 떨림은 ±0.01.
    임계값을 0.03~0.08 사이 어디에 둬도 10회 판정이 전부 같아, 그 가운데인 0.05 로 둔다.
    0.07 로 두면 제일 얇은 회차의 여유가 0.008(떨림 한 칸)뿐이었다.
    """

    change_delta: float = 0.05          # LIMO 위 굽힘과 앞뒤 굽힘이 이만큼 달라야 판정
    bottom_band: float = 0.03           # 가장 낮은 높이에서 이만큼(화면 비율) 안쪽을 'LIMO 위' 로 본다
    settle_seconds: float = 0.15        # 방문 앞뒤 (화면 가장자리) 값은 버린다
    # 이만큼 안 보이면 나간 것. 박스에 손가락이 가려 검출이 잠깐 끊기는 일이 있어 0 으로 두지 않는다.
    lost_grace_seconds: float = 0.4
    # 한 방문 제한 시간. 실카메라에서 자연스러운 놓기·가져가기가 2~6초 걸렸다.
    timeout_seconds: float = 10.0
    smoothing: float = 0.5              # 굽힘 지수 이동 평균 가중치 (1 이면 거르지 않음)

    def __post_init__(self):
        for name in ("settle_seconds", "lost_grace_seconds"):
            if getattr(self, name) < 0:
                raise ValueError("{} 는 0 이상이어야 합니다.".format(name))
        if not 0 < self.change_delta < 0.5:
            raise ValueError("change_delta 는 0~0.5 사이여야 합니다.")
        if not 0 < self.bottom_band < 1:
            raise ValueError("bottom_band 는 0~1 사이여야 합니다.")
        if self.timeout_seconds <= 2 * self.settle_seconds:
            raise ValueError("timeout_seconds 가 settle_seconds 의 두 배보다 커야 합니다.")
        if not 0 < self.smoothing <= 1:
            raise ValueError("smoothing 은 0 초과 1 이하여야 합니다.")


class ReleaseState(Enum):
    IDLE = auto()       # 손이 없음
    WATCHING = auto()   # 손이 LIMO 위에 있음. 나가면 판정
    EXPIRED = auto()    # 시간 초과를 냈음. 손이 나갈 때까지 보지 않음


class Verdict(Enum):
    """한 방문의 판정."""

    PASSED = auto()     # 지나가기만 함
    PLACED = auto()     # 놓고 빠짐
    TAKEN = auto()      # 쥐고 가져감


def _largest(hands):
    """손이 둘 이상이면 화면에 가장 크게 보이는 손 (계획안 9장)."""
    return max(hands, key=lambda h: getattr(h, "bbox_area", 0.0), default=None)


def judge(samples, config):
    """방문 하나의 (t, 굽힘, 높이) 들로 판정. (Verdict, 내용 dict). 로그 분석에도 쓴다."""
    c = config
    if not samples:
        return Verdict.PASSED, {}
    t_first, t_last = samples[0][0], samples[-1][0]
    kept = [s for s in samples if t_first + c.settle_seconds <= s[0] <= t_last - c.settle_seconds]
    if len(kept) < 3:
        return Verdict.PASSED, {}
    y_low = max(s[2] for s in kept)
    at = [i for i, s in enumerate(kept) if s[2] >= y_low - c.bottom_band]
    b0, b1 = at[0], at[-1]
    base = float(np.median([s[1] for s in kept[b0:b1 + 1]]))
    approach = [s[1] for s in kept[:b0]]
    leave = [s[1] for s in kept[b1 + 1:]]
    info = dict(base=base,
                approach=float(np.median(approach)) if approach else None,
                leave_min=min(leave) if leave else None,
                leave_max=max(leave) if leave else None)
    if approach and base - info["approach"] >= c.change_delta:
        return Verdict.TAKEN, info
    if leave and base - info["leave_min"] >= c.change_delta:
        return Verdict.PLACED, info
    if leave and info["leave_max"] - base >= c.change_delta:
        return Verdict.TAKEN, info
    return Verdict.PASSED, info


class ReleaseTracker:
    """손 관절 움직임으로 놓는 순간을 잡아 KitEvent 를 낸다.

        tracker = ReleaseTracker()
        tracker.set_armed(True)                       # 셀이 KIT_READY 일 때만
        event = tracker.update(t, detector.detect(image, t))

    hands 의 원소는 `.world` (21, 3), `.center` (x, y) 를 가진 것이면 된다 (hand_gesture.detector.Hand).
    """

    def __init__(self, config=None):
        self.config = config or ReleaseConfig()
        self._armed = False
        self._last = None           # 마지막으로 확정된 (Verdict, 내용). 다음 판정까지 남는다
        self._scene = None          # 마지막으로 받은 화면 상태. 판정 시점의 값이 쓰인다
        self.reset()

    # ---- 상태 ----

    def reset(self):
        self._state = ReleaseState.IDLE
        self._curl = None           # 거른 굽힘 (손이 없으면 None)
        self._samples = []          # 이번 방문의 (t, 굽힘, 높이)
        self._lost_since = None

    @property
    def state(self):
        return self._state

    @property
    def curl(self):
        """화면 표시·튜닝용. 지금의 거른 굽힘, 손이 없으면 None."""
        return self._curl

    def guess(self):
        """화면 표시·튜닝용. 지금 손이 나가면 나올 판정 (Verdict, 내용)."""
        return judge(self._samples, self.config)

    @property
    def last(self):
        """화면 표시용. 마지막으로 확정된 (Verdict, 내용), 아직 없으면 None. 다음 판정이 날 때까지 남는다."""
        return self._last

    @property
    def box_on_deck(self):
        """적재함에 박스가 보이나. True/False, 근거를 못 받았으면 None (화면 표시·거부권용)."""
        return None if self._scene is None else self._scene.box_on_limo_deck

    @property
    def armed(self):
        return self._armed

    def set_armed(self, armed):
        """셀이 KIT_READY 로 바뀌면 True, 아니면 False. 바뀔 때마다 처음부터 다시 센다.

        화면 상태도 버린다. 지난 LIMO 에 박스가 있었다는 판단이 다음 LIMO 의 전달을
        허락하는 데 쓰이면 안 된다.
        """
        armed = bool(armed)
        if armed != self._armed:
            self._armed = armed
            self._last = None
            self._scene = None
            self.reset()

    # ---- 한 프레임 ----

    def update(self, t, hands, scene=None):
        """프레임 하나를 넣는다. 확정된 이벤트가 있으면 KitEvent, 없으면 None.

        scene: SceneObservation. box_on_limo_deck 이 False 면 '놓았다' 판정을 거부한다.
        안 주면 손 움직임만으로 판정한다 (M1 보장 없음, 모듈 설명 참고).
        """
        hand = _largest(hands or [])
        if hand is None:
            return self.update_curl(t, None, None, scene)
        return self.update_curl(t, finger_curl(hand.world), float(hand.center[1]), scene)

    def update_curl(self, t, raw_curl, y, scene=None):
        """굽힘·높이로 직접 한 프레임 (손이 없으면 raw_curl=None). 로그 재생·시험용."""
        if not self._armed:
            return None
        if scene is not None:
            self._scene = scene
        self._measure(raw_curl)
        if self._curl is None:
            return self._missing(t)
        self._lost_since = None
        if self._state is ReleaseState.EXPIRED:
            return None
        if self._state is ReleaseState.IDLE:
            self._state = ReleaseState.WATCHING
        self._samples.append((t, self._curl, y))
        if t - self._samples[0][0] > self.config.timeout_seconds:
            self._state = ReleaseState.EXPIRED
            self._samples = []
            log.info("CANCELLED(TIMEOUT) t=%.2f", t)
            return KitEvent(t, KitEventType.CANCELLED, CancelReason.TIMEOUT)
        return None

    # ---- 내부 ----

    def _measure(self, raw):
        if raw is None:
            self._curl = None
            return
        a = self.config.smoothing
        self._curl = raw if self._curl is None else a * raw + (1 - a) * self._curl

    def _missing(self, t):
        if self._state is ReleaseState.IDLE:
            return None
        if self._lost_since is None:
            self._lost_since = t
        if t - self._lost_since < self.config.lost_grace_seconds:
            return None
        expired = self._state is ReleaseState.EXPIRED
        verdict, info = judge(self._samples, self.config)
        self.reset()
        if not expired:
            self._last = (verdict, info)
        log.info("방문 판정 %s %s t=%.2f", verdict.name, info, t)
        if verdict is Verdict.PLACED:
            if self.box_on_deck is False:
                # 놓는 손짓은 맞는데 적재함이 비어 있다. 빈손으로 주먹을 쥐고 펴면 이렇게 보인다.
                log.info("놓는 동작이었지만 적재함에 박스가 없다 → CANCELLED(NO_OBJECT) t=%.2f", t)
                return KitEvent(t, KitEventType.CANCELLED, CancelReason.NO_OBJECT)
            return KitEvent(t, KitEventType.HANDED_OVER)
        if verdict is Verdict.TAKEN:
            return KitEvent(t, KitEventType.CANCELLED, CancelReason.OUT_OF_ZONE)
        return None
