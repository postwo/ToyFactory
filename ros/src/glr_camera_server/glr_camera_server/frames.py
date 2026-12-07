"""ROS 영상 메시지 → numpy (cv_bridge 없이).

~/.local 의 NumPy 2.x 가 cv_bridge 와 부딪히는 일이 있어서, 필요한 인코딩만 직접 변환한다.
그리고 '항상 최신 프레임만' 처리하도록 최신 프레임 하나만 들고 있는다 (오래된 프레임은 버린다).
"""
import threading
import time
from dataclasses import dataclass

import numpy as np


def image_to_bgr(msg) -> np.ndarray:
    enc = msg.encoding.lower()
    if enc not in ('rgb8', 'bgr8'):
        raise ValueError(f'지원하지 않는 컬러 인코딩: {msg.encoding}')
    a = np.frombuffer(msg.data, np.uint8).reshape(msg.height, msg.step)[:, :msg.width * 3]
    a = a.reshape(msg.height, msg.width, 3)
    return np.ascontiguousarray(a[..., ::-1]) if enc == 'rgb8' else a.copy()


def image_to_depth_mm(msg) -> np.ndarray:
    if msg.encoding not in ('16UC1', 'mono16'):
        raise ValueError(f'지원하지 않는 깊이 인코딩: {msg.encoding}')
    a = np.frombuffer(msg.data, np.uint16).reshape(msg.height, msg.step // 2)[:, :msg.width]
    return a.copy()


@dataclass
class Frame:
    color: np.ndarray
    depth: np.ndarray
    rx: float            # 컬러 프레임을 받은 시각 (monotonic). 지연 측정의 시작점
    stamp: float         # 카메라 시각 [s]


class LatestFrames:
    """컬러·깊이 최신값 하나씩. 두 시각이 max_skew_s 안으로 맞는 쌍이 있을 때만 꺼내 준다."""

    def __init__(self, max_skew_s: float = 0.1) -> None:
        self._lock = threading.Lock()
        self._color = None      # (bgr, rx, stamp)
        self._depth = None      # (depth, stamp)
        self._taken = -1.0
        self.max_skew_s = max_skew_s

    def put_color(self, bgr: np.ndarray, stamp: float) -> None:
        with self._lock:
            self._color = (bgr, time.monotonic(), stamp)

    def put_depth(self, depth: np.ndarray, stamp: float) -> None:
        with self._lock:
            self._depth = (depth, stamp)

    def take(self) -> Frame | None:
        """아직 처리 안 한 최신 쌍. 없으면 None."""
        with self._lock:
            if self._color is None or self._depth is None:
                return None
            bgr, rx, c_stamp = self._color
            depth, d_stamp = self._depth
            if rx <= self._taken or abs(c_stamp - d_stamp) > self.max_skew_s:
                return None
            self._taken = rx
        return Frame(bgr, depth, rx, c_stamp)

    def age(self) -> float | None:
        with self._lock:
            return None if self._color is None else time.monotonic() - self._color[1]
