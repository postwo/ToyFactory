"""프레임별 결과를 다수결로 확정."""
from collections import Counter, deque

from .config import ConfirmConfig
from .labels import Gesture


class MajorityVoteConfirmer:
    """최근 window 프레임 중 min_votes 이상 같은 결과가 나오면 확정.

    새 결과가 기준을 넘기 전까지는 이전 확정값을 유지함 (히스테리시스). 손 모양이 바뀌는 중간의
    애매한 프레임 때문에 확정값이 깜빡이지 않음. 손을 내리면 NONE이 쌓여 NONE으로 확정됨.
    """

    def __init__(self, config=None):
        c = config or ConfirmConfig()
        self.min_votes = c.min_votes
        self._history = deque(maxlen=c.window)
        self._counts = Counter()
        self.confirmed = Gesture.NONE
        self.confidence = 0.0

    def reset(self):
        self._history.clear()
        self._counts.clear()
        self.confirmed = Gesture.NONE
        self.confidence = 0.0

    def update(self, gesture, probability):
        """확정값이 바뀌었으면 새 Gesture, 아니면 None."""
        if len(self._history) == self._history.maxlen:
            old, _ = self._history[0]
            self._counts[old] -= 1
        self._history.append((gesture, probability))
        self._counts[gesture] += 1

        votes = self._counts[gesture]
        if votes >= self.min_votes and gesture is not self.confirmed:
            self.confirmed = gesture
            probs = [p for g, p in self._history if g is gesture]
            self.confidence = sum(probs) / len(probs)
            return gesture
        return None


class HoldGate:
    """확정값이 라벨별 hold_seconds 이상 유지돼야 그 값을 내보냄 (예: OK 사인 2초).

    유지 시간이 0인 라벨은 확정된 순간 바로 나옴. 유지 중에 확정값이 바뀌면 처음부터 다시 셈.
    같은 확정 구간에서는 한 번만 나옴.
    """

    def __init__(self, hold_seconds=None):
        """hold_seconds: {라벨 이름: 초}. 기본은 ConfirmConfig의 값."""
        self.hold_seconds = ConfirmConfig().hold_seconds if hold_seconds is None else hold_seconds
        self.reset()

    def reset(self):
        self._gesture = Gesture.NONE
        self._since = 0.0
        self._pending = False

    def update(self, confirmed, timestamp):
        """프레임마다 호출. 이번 프레임에 명령으로 보낼 Gesture, 아니면 None."""
        if confirmed is not self._gesture:
            self._gesture, self._since = confirmed, timestamp
            self._pending = True
        if self._pending and timestamp - self._since >= self.hold_seconds.get(confirmed.value, 0.0):
            self._pending = False
            return confirmed
        return None
