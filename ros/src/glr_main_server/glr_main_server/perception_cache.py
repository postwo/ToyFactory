"""카메라 서버가 발행한 인식 결과의 최신값 캐시 (ROS 와 무관한 순수 Python, 스레드 안전).

결과가 얼마나 오래됐는지는 **받은 시각**(monotonic)으로 잰다. 메시지의 stamp 는 PC 간 시계가 어긋나면 믿을 수 없어서
참고용으로만 보관한다. 오래된 결과(기본 0.3초 초과)는 제어가 쓰지 않는다.

스트림: detections(과일 목록), box_pose(박스 위치), lid_state(뚜껑 열림/닫힘), card_order(카드 순서)
"""
import threading
import time
from collections import deque
from typing import Any

STREAMS = ('detections', 'box_pose', 'lid_state', 'card_order')


class PerceptionCache:
    def __init__(self, max_age_s: float = 0.3, limits: dict[str, float] | None = None) -> None:
        self.max_age_s = max_age_s
        self.limits = dict(limits or {})          # 스트림별 허용 나이 (예: card_order 는 길게)
        self._lock = threading.Lock()
        self._data: dict[str, Any] = {}
        self._rx: dict[str, float] = {}
        self._stamp: dict[str, float | None] = {}
        self._times: dict[str, deque] = {s: deque(maxlen=30) for s in STREAMS}

    def limit(self, name: str) -> float:
        return self.limits.get(name, self.max_age_s)

    def update(self, name: str, data: Any, stamp: float | None = None) -> None:
        now = time.monotonic()
        with self._lock:
            self._data[name], self._rx[name], self._stamp[name] = data, now, stamp
            self._times[name].append(now)

    def age(self, name: str) -> float | None:
        with self._lock:
            rx = self._rx.get(name)
        return None if rx is None else time.monotonic() - rx

    def is_fresh(self, name: str) -> bool:
        a = self.age(name)
        return a is not None and a <= self.limit(name)

    def get(self, name: str) -> dict[str, Any]:
        """{'data', 'age_s', 'stale', 'stamp'}. 한 번도 못 받았으면 data=None, stale=True."""
        with self._lock:
            data, rx, stamp = self._data.get(name), self._rx.get(name), self._stamp.get(name)
        age = None if rx is None else time.monotonic() - rx
        return {'data': data, 'age_s': None if age is None else round(age, 3),
                'stale': age is None or age > self.limit(name), 'stamp': stamp}

    def fps(self, name: str = 'detections') -> float:
        """최근 수신 주기로 잰 초당 프레임 수. 1초 넘게 안 오면 0."""
        with self._lock:
            ts = list(self._times[name])
        if len(ts) < 2 or time.monotonic() - ts[-1] > 1.0:
            return 0.0
        span = ts[-1] - ts[0]
        return (len(ts) - 1) / span if span > 0 else 0.0

    def summary(self) -> dict[str, Any]:
        out = {}
        for n in STREAMS:
            g = self.get(n)
            out[n] = {'age_s': g['age_s'], 'stale': g['stale']}
        out['detections']['fps'] = round(self.fps('detections'), 1)
        return out
