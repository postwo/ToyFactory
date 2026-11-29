"""깊이 프레임에서 거리와 노이즈를 계산한다. ROS와 무관한 순수 계산이라 NumPy만 쓴다.

  - 거리(mm): ROI 중앙값
  - 유효 비율: 깊이가 0이 아닌 픽셀 비율
  - 시간 노이즈(mm): 픽셀별 프레임 간 표준편차의 중앙값
  - 공간 노이즈(mm): 한 프레임 평면 맞춤 후 잔차 표준편차의 평균
"""
from dataclasses import dataclass
from typing import Optional, Sequence

import numpy as np

MIN_VALID_RATIO = 0.05  # ROI 안에서 깊이가 있는 픽셀이 이보다 적으면 거리를 구하지 않는다
MIN_PLANE_PIXELS = 100  # 평면 맞춤에 필요한 최소 픽셀 수


@dataclass(frozen=True)
class NoiseResult:
    dist_mm: float
    valid: float
    temporal_mm: float
    spatial_mm: float


class Roi:
    """정사각형 관심 영역. 중심 좌표와 한 변 길이(px)."""

    def __init__(self, cx: int, cy: int, size: int):
        self.cx, self.cy, self.size = cx, cy, size

    @property
    def x0(self) -> int:
        return self.cx - self.size // 2

    @property
    def y0(self) -> int:
        return self.cy - self.size // 2

    def crop(self, frame: np.ndarray) -> np.ndarray:
        return frame[self.y0:self.y0 + self.size, self.x0:self.x0 + self.size]


def measure_distance(depth: np.ndarray, roi: Roi):
    """한 프레임의 ROI 거리(mm)와 유효 비율(0~1). 깊이가 거의 없으면 거리는 nan."""
    patch = roi.crop(depth)
    valid = patch[patch > 0]
    ratio = valid.size / patch.size if patch.size else 0.0
    dist = float(np.median(valid)) if valid.size > MIN_VALID_RATIO * patch.size else float("nan")
    return dist, ratio


def analyze_noise(frames: Sequence[np.ndarray], roi: Roi) -> NoiseResult:
    """여러 프레임으로 시간·공간 노이즈를 계산한다."""
    size = roi.size
    d = np.stack([roi.crop(f) for f in frames]).astype(np.float32)
    valid = d > 0
    valid_ratio = float(valid.mean())
    nan = float("nan")
    if valid_ratio < MIN_VALID_RATIO:
        return NoiseResult(nan, valid_ratio, nan, nan)

    dist = float(np.nanmedian(np.where(valid, d, np.nan)))
    # 항상 유효한 픽셀만 시간 노이즈 계산
    always = valid.all(axis=0)
    temporal = float(np.median(d.std(axis=0)[always])) if always.any() else nan
    # 평면 맞춤 잔차(공간 노이즈)
    yy, xx = np.mgrid[0:size, 0:size]
    residuals = []
    for f in d:
        v = f > 0
        if v.sum() < MIN_PLANE_PIXELS:
            continue
        a = np.c_[xx[v], yy[v], np.ones(v.sum())]
        coef, *_ = np.linalg.lstsq(a, f[v], rcond=None)
        residuals.append((f[v] - a @ coef).std())
    spatial = float(np.mean(residuals)) if residuals else nan
    return NoiseResult(dist, valid_ratio, temporal, spatial)


def centered_roi(frame_shape, size: int, cx: Optional[int] = None, cy: Optional[int] = None) -> Roi:
    """중심을 주지 않으면 화면 중앙에 ROI를 만든다."""
    h, w = frame_shape[:2]
    return Roi(w // 2 if cx is None else cx, h // 2 if cy is None else cy, size)


def median_depth(frames: Sequence[np.ndarray]) -> np.ndarray:
    """깊이 0(못 잰 곳)을 뺀 픽셀별 중앙값. 전부 0 이면 0. np.nanmedian 을 정수로 자른 값과 같고 훨씬 빠르다."""
    ordered = np.sort(np.stack(frames), axis=0)          # 0 이 앞에 모인다
    zeros = (ordered == 0).sum(axis=0)
    last = len(frames) - 1
    low = np.minimum(zeros + (len(frames) - zeros - 1) // 2, last)
    high = np.minimum(zeros + (len(frames) - zeros) // 2, last)

    def pick(index):
        return np.take_along_axis(ordered, index[None], axis=0)[0].astype(np.uint32)

    return ((pick(low) + pick(high)) // 2).astype(np.uint16)
