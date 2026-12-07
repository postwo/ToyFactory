"""데이터 수집 진행 상태 (대기 → 카운트다운 → 녹화). 화면이나 키 입력과는 분리되어 있음."""
from dataclasses import dataclass
from enum import Enum, auto

from .config import CollectConfig


class CollectState(Enum):
    IDLE = auto()
    COUNTDOWN = auto()
    RECORDING = auto()


@dataclass(frozen=True)
class SessionResult:
    session: int
    label: str
    saved: int


class SampleCollector:
    """start(label)을 부르면 delay초 뒤부터 손이 보이는 프레임을 count개 저장."""

    def __init__(self, writer, first_session=0, config=None):
        """config: CollectConfig (저장할 프레임 수 count, 대기 시간 delay)."""
        config = config or CollectConfig()
        self._writer = writer
        self.session = first_session
        self.count = config.count
        self.delay = config.delay
        self.state = CollectState.IDLE
        self.label = None
        self.saved = 0
        self._start_at = 0.0

    @property
    def busy(self):
        return self.state is not CollectState.IDLE

    def start(self, label, now):
        if self.busy:
            return False
        self.label, self.saved, self._start_at = label, 0, now + self.delay
        self.state = CollectState.COUNTDOWN
        return True

    def remaining(self, now):
        return max(0.0, self._start_at - now)

    def update(self, hand, now):
        """프레임마다 호출. 한 회차가 끝나면 SessionResult, 아니면 None."""
        if self.state is CollectState.COUNTDOWN and now >= self._start_at:
            self.state = CollectState.RECORDING
        if self.state is not CollectState.RECORDING or hand is None:
            return None
        self._writer.write(self.session, self.label, hand)
        self.saved += 1
        if self.saved >= self.count:
            return self._finish()
        return None

    def stop(self):
        """중간에 끝낼 때. 저장된 것이 있으면 그 회차도 결과로 돌려줌."""
        return self._finish() if self.state is CollectState.RECORDING and self.saved else None

    def _finish(self):
        self._writer.flush()
        result = SessionResult(self.session, self.label, self.saved)
        self.session += 1
        self.state, self.label = CollectState.IDLE, None
        return result
