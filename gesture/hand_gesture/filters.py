"""랜드마크 떨림 제거 (One Euro 필터).

Casiez et al., "1€ Filter: A Simple Speed-based Low-pass Filter for Noisy Input in Interactive Systems", CHI 2012.
움직임이 느리면 차단 주파수를 낮춰 떨림을 거르고, 빠르면 높여 지연을 줄이는 적응형 저역 통과 필터.
단순 이동 평균보다 손 모양이 바뀔 때 덜 늦게 따라감.
"""
import math
from dataclasses import replace

import numpy as np

from .config import SmoothingConfig


class OneEuroFilter:
    """배열 원소마다 독립적으로 적용되는 One Euro 필터."""

    def __init__(self, min_cutoff=1.0, beta=0.0, d_cutoff=1.0):
        self.min_cutoff = min_cutoff
        self.beta = beta
        self.d_cutoff = d_cutoff
        self.reset()

    def reset(self):
        self._x = None
        self._dx = None
        self._t = None

    @staticmethod
    def _alpha(cutoff, dt):
        tau = 1.0 / (2 * math.pi * cutoff)
        return 1.0 / (1.0 + tau / dt)

    def __call__(self, x, t):
        x = np.asarray(x, dtype=np.float64)
        if self._x is None or t <= self._t:
            self._x, self._dx, self._t = x.copy(), np.zeros_like(x), t
            return x.astype(np.float32)
        dt = t - self._t
        dx = (x - self._x) / dt
        a_d = self._alpha(self.d_cutoff, dt)
        self._dx = a_d * dx + (1 - a_d) * self._dx
        cutoff = self.min_cutoff + self.beta * np.abs(self._dx)
        a = self._alpha(cutoff, dt)
        self._x = a * x + (1 - a) * self._x
        self._t = t
        return self._x.astype(np.float32)


class HandSmoother:
    """Hand의 화면 좌표와 world 좌표를 각각 필터링. 손을 놓치거나 왼손/오른손이 바뀌면 초기화."""

    def __init__(self, config=None):
        c = config or SmoothingConfig()
        self.enabled = c.enabled
        self._image = OneEuroFilter(c.min_cutoff, c.beta_image, c.d_cutoff)
        self._world = OneEuroFilter(c.min_cutoff, c.beta_world, c.d_cutoff)
        self._handedness = None
        self._max_gap = c.max_gap
        self._last_t = None

    def reset(self):
        self._image.reset()
        self._world.reset()
        self._handedness = None
        self._last_t = None

    def __call__(self, hand, t):
        if hand is None:
            self.reset()
            return None
        if not self.enabled:
            return hand
        # 왼손/오른손이 바뀌었거나 프레임 사이가 오래 비었으면 이전 값과 섞지 않음
        gap = self._last_t is not None and t - self._last_t > self._max_gap
        if hand.handedness != self._handedness or gap:
            self.reset()
            self._handedness = hand.handedness
        self._last_t = t
        return replace(hand, landmarks=self._image(hand.landmarks, t), world=self._world(hand.world, t))
