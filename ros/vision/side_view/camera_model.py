"""옆에서 비스듬히 보는 고정 웹캠의 모델. 로봇에 접속하지 않고 계산만 한다.

좌표는 'TCP 좌표'다: 손목 방향을 고정한 채 TCP 를 (x, y, z) [mm] 에 두었을 때, 잡은 과일의 구멍이 화면 어디에 보이는가.
구멍과 TCP 의 차이는 모델의 이동 벡터에 흡수되므로 따로 재지 않는다. 과일을 다시 집으면 모델을 다시 맞춘다.

카메라 내부값은 초점 거리 하나만 미지수로 두고(중심 = 화면 가운데, 왜곡 없음), 자세는 cv2.solvePnP 로 구한다.
"""
from dataclasses import dataclass
from typing import Sequence, Tuple

import cv2
import numpy as np

MIN_SAMPLES = 6


@dataclass(frozen=True)
class SideCameraModel:
    focal_px: float
    center: Tuple[float, float]
    rvec: np.ndarray
    tvec: np.ndarray
    rms_px: float

    @property
    def matrix(self) -> np.ndarray:
        return _matrix(self.focal_px, self.center)

    def project(self, points: np.ndarray) -> np.ndarray:
        pixels, _ = cv2.projectPoints(np.ascontiguousarray(points, float).reshape(-1, 3), self.rvec, self.tvec, self.matrix, None)
        return pixels.reshape(-1, 2)

    def target_at(self, pixel: Sequence[float], z: float) -> np.ndarray:
        """화면의 한 점(막대 끝)에 구멍이 오는 TCP x, y. z 는 구멍이 그 점에 닿을 때의 TCP 높이."""
        rotation, _ = cv2.Rodrigues(self.rvec)
        origin = -rotation.T @ self.tvec.ravel()
        ray = rotation.T @ np.linalg.inv(self.matrix) @ np.array([pixel[0], pixel[1], 1.0])
        if abs(ray[2]) < 1e-9:
            raise ValueError("시선이 수평이라 높이로 교점을 구할 수 없다")
        distance = (z - origin[2]) / ray[2]
        if distance <= 0:
            raise ValueError("교점이 카메라 뒤에 있다: z 값이나 점을 확인")
        return (origin + distance * ray)[:2]


def _matrix(focal: float, center: Tuple[float, float]) -> np.ndarray:
    return np.array([[focal, 0.0, center[0]], [0.0, focal, center[1]], [0.0, 0.0, 1.0]])


def _solve(points: np.ndarray, pixels: np.ndarray, focal: float, center) -> SideCameraModel:
    matrix = _matrix(focal, center)
    ok, rvec, tvec = cv2.solvePnP(points, pixels, matrix, None, flags=cv2.SOLVEPNP_SQPNP)
    if not ok:
        raise ValueError("자세를 풀지 못했다")
    rvec, tvec = cv2.solvePnPRefineLM(points, pixels, matrix, None, rvec, tvec)
    projected, _ = cv2.projectPoints(points, rvec, tvec, matrix, None)
    rms = float(np.sqrt(np.mean(np.sum((projected.reshape(-1, 2) - pixels) ** 2, axis=1))))
    return SideCameraModel(focal, tuple(center), rvec, tvec, rms)


def fit(points: np.ndarray, pixels: np.ndarray, image_size: Tuple[int, int],
        focal_range: Tuple[float, float] = (500.0, 2500.0)) -> SideCameraModel:
    """TCP 위치들과 그때 본 구멍 픽셀로 모델을 맞춘다. 점은 6개 이상, 한 평면에 있으면 안 된다."""
    # CSV 를 잘라 낸 배열은 메모리가 이어져 있지 않아 OpenCV 가 거절한다
    points = np.ascontiguousarray(points, float).reshape(-1, 3)
    pixels = np.ascontiguousarray(pixels, float).reshape(-1, 2)
    if len(points) < MIN_SAMPLES or len(points) != len(pixels):
        raise ValueError(f"표본은 {MIN_SAMPLES}개 이상이고 위치와 픽셀 수가 같아야 한다")
    if np.linalg.svd(points - points.mean(0), compute_uv=False)[2] < 5.0:
        raise ValueError("표본이 거의 한 평면이다: 높이를 다르게 해서 다시 잰다")
    center = (image_size[0] / 2.0, image_size[1] / 2.0)
    low, high = focal_range
    for _ in range(4):  # 초점 거리를 점점 촘촘히 찾는다
        grid = np.linspace(low, high, 21)
        models = [_solve(points, pixels, f, center) for f in grid]
        best = int(np.argmin([m.rms_px for m in models]))
        step = grid[1] - grid[0]
        low, high = max(focal_range[0], grid[best] - step), min(focal_range[1], grid[best] + step)
    return models[best]


def uncertainty(points: np.ndarray, pixels: np.ndarray, image_size, pixel: Sequence[float], z: float,
                noise_px: float = 1.0, z_error_mm: float = 3.0, trials: int = 40, seed: int = 0) -> Tuple[float, float]:
    """(픽셀 잡음에 의한 목표 xy 오차 RMS, 닿는 높이를 z_error_mm 틀렸을 때의 xy 오차) [mm]."""
    rng = np.random.default_rng(seed)
    base_model = fit(points, pixels, image_size)
    base = base_model.target_at(pixel, z)
    errors = []
    for _ in range(trials):
        noisy = np.asarray(pixels, float) + rng.normal(0, noise_px, np.shape(pixels))
        aim = np.asarray(pixel, float) + rng.normal(0, noise_px, 2)
        errors.append(np.linalg.norm(fit(points, noisy, image_size).target_at(aim, z) - base))
    by_height = np.linalg.norm(base_model.target_at(pixel, z + z_error_mm) - base)
    return float(np.sqrt(np.mean(np.square(errors)))), float(by_height)
