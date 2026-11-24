"""색(HSV) 기반 과일 검출과 구멍 방향 판별. 카메라 서버(PC1)와 ros/vision 도구가 함께 쓰는 **유일한** 구현이다.

색으로 덩어리를 찾아 가장 큰 것을 그 과일로 본다. 하양은 틀 벽도 하얘서, 갈색 바닥(골판지)의
볼록 껍질 안쪽에서 가는 선(벽)을 지운 덩어리만 인정한다.
구멍 판정: 과일 색이 아닌 채로 덩어리에 둘러싸인 빈 곳을 구멍으로 본다. 구멍이 옆을 향해 눕혀진 과일은 위에서 안 보인다.
빨강은 구멍이 어두운 고무 마개 안에 있어서 아직 판정하지 않는다.

색 범위는 갈색 골판지 바닥에서, 카메라 노출을 고정한 상태(ros/vision/camera_exposure.sh)로 시험한 값이다.
조명이나 노출이 바뀌면 다시 맞춰야 한다. 박스 안(무채색)에서의 튜닝은 계획 1-12.
"""
from dataclasses import dataclass
from typing import Dict, Optional

import cv2
import numpy as np

from glr_camera_server.imaging import BASE_WIDTH, odd as _odd  # noqa: F401  (BASE_WIDTH 는 예전 import 호환)

MIN_AREA_PX = 250
DEPTH_PATCH = 5  # 중심 주변 이 반지름(px) 안의 깊이 중앙값을 쓴다


@dataclass
class Blob:
    name: str
    cx: float
    cy: float
    area: int
    depth_mm: float


def _largest(mask: np.ndarray, scale: float = 1.0) -> Optional[np.ndarray]:
    k = _odd(3 * scale)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((k, k), np.uint8))
    n, labels, stats, _ = cv2.connectedComponentsWithStats(mask)
    if n <= 1:
        return None
    idx = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    if stats[idx, cv2.CC_STAT_AREA] < MIN_AREA_PX * scale * scale:
        return None
    return labels == idx


def _floor_hull(hsv: np.ndarray, scale: float = 1.0) -> np.ndarray:
    """갈색 바닥의 볼록 껍질 마스크."""
    floor = cv2.inRange(hsv, (12, 60, 70), (24, 160, 190))
    k = _odd(9 * scale)
    floor = cv2.morphologyEx(floor, cv2.MORPH_CLOSE, np.ones((k, k), np.uint8))
    n, labels, stats, _ = cv2.connectedComponentsWithStats(floor)
    hull_mask = np.zeros_like(floor)
    if n > 1:
        big = labels == (1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA])))
        pts = cv2.findNonZero(big.astype(np.uint8))
        cv2.fillConvexPoly(hull_mask, cv2.convexHull(pts), 255)
    return hull_mask


def color_masks(bgr: np.ndarray) -> Dict[str, np.ndarray]:
    scale = bgr.shape[1] / BASE_WIDTH
    hsv = cv2.cvtColor(cv2.GaussianBlur(bgr, (_odd(5 * scale),) * 2, 0), cv2.COLOR_BGR2HSV)
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    hull = _floor_hull(hsv, scale)
    white = ((s < 55) & (v > 140)).astype(np.uint8) * 255
    k = _odd(15 * scale)  # 먼저 닫아서 구멍을 메우고, 열어서 가는 벽선을 지운다
    white = cv2.morphologyEx(white, cv2.MORPH_CLOSE, np.ones((k, k), np.uint8))
    white = cv2.morphologyEx(white, cv2.MORPH_OPEN, np.ones((k, k), np.uint8))  # 가는 벽선 제거
    k = _odd(12 * scale)  # 틀 윗벽에 붙은 과일도 잡도록 껍질을 조금 넓힌다
    white[cv2.dilate(hull, np.ones((k, k), np.uint8)) == 0] = 0
    return {
        "red": (((h <= 5) | (h >= 172)) & (s > 110) & (v > 110)).astype(np.uint8) * 255,
        "orange": ((h >= 8) & (h <= 14) & (s > 135) & (v > 140)).astype(np.uint8) * 255,
        "lime": ((h >= 24) & (h <= 40) & (s > 40) & (s < 140) & (v > 130)).astype(np.uint8) * 255,
        "blue": ((h >= 90) & (h <= 115) & (s > 90) & (v > 70)).astype(np.uint8) * 255,
        "white": white,
    }


BOX_DARK_RATIO = 0.8  # 박스 장면: 덩어리 밝기 중앙값의 이 비율보다 어두우면 구멍 후보


def box_raw_masks(bgr: np.ndarray) -> Dict[str, np.ndarray]:
    """키트박스 안 장면용 색 마스크 (1280x720, 노출 100/64/5400 고정, 2026-11-23 scan_box 사진에서 맞춘 값).

    이름은 과일 색이다: pink=딸기(분홍+초록 꼭지), red=빨간 공, orange=주황 블록, yellow=노랑 블록,
    lime=진한 연두 블록, lightgreen=연한 연두 블록, white=연노랑 원통, blue=연한 파란 공, navy=진한 파란 공.
    하양 큐브(점 무늬)는 박스 벽·바닥과 색이 같아서 색으로는 못 찾는다 (box2 사진: 큐브 H 145 S 17 V 180, 벽 H 139 S 27 V 157).
    박스 밖의 노란 테이프와 비슷한 색이 있으니 박스 영역(ROI)으로 제한해서 쓴다 (detect_box).
    """
    hsv = cv2.cvtColor(cv2.GaussianBlur(bgr, (5, 5), 0), cv2.COLOR_BGR2HSV)
    h, s, v = [hsv[..., i].astype(int) for i in range(3)]

    def m(cond):
        return cond.astype(np.uint8) * 255

    return {
        "pink": m((h >= 160) & (h <= 178) & (s >= 45) & (s <= 125) & (v >= 70) & (v <= 155)),
        "red": m(((h >= 172) | (h <= 4)) & (s >= 125) & (v >= 125)),
        "orange": m((h >= 5) & (h <= 11) & (s >= 120) & (v >= 120)),
        "yellow": m((h >= 14) & (h <= 21) & (s >= 110) & (v >= 110)),
        "lime": m((h >= 21) & (h <= 33) & (s >= 90) & (v >= 80)),
        "lightgreen": m((h >= 22) & (h <= 36) & (s >= 35) & (s < 90) & (v >= 100)),
        "white": m((h >= 10) & (h <= 20) & (s >= 35) & (s <= 85) & (v >= 125)),
        "blue": m((h >= 116) & (h <= 132) & (s >= 45) & (v >= 80)),
        "navy": m((h >= 98) & (h <= 114) & (s >= 60) & (v >= 70)),
    }


def detect_box(bgr: np.ndarray, depth: Optional[np.ndarray], roi: "tuple") -> Dict[str, "tuple"]:
    """박스 안 과일별 (Blob, Hole). roi = (x0, y0, x1, y1) 픽셀. 박스 위치 추정(1-7)이 생기면 그 결과로 roi 를 준다."""
    x0, y0, x1, y1 = roi
    out = {}
    for name, mask in box_raw_masks(bgr).items():
        m = np.zeros_like(mask)
        m[y0:y1, x0:x1] = mask[y0:y1, x0:x1]
        blob = _largest(m, bgr.shape[1] / BASE_WIDTH)
        if blob is None:
            continue
        found = detect_one(bgr, depth, name, blob)
        out[name] = (found, _box_hole(bgr, name, blob))
    return out


def _box_hole(bgr: np.ndarray, name: str, blob: np.ndarray) -> "Hole":
    raw = box_raw_masks(bgr)[name] > 0
    return find_hole(bgr, name, blob, raw=raw, dark_ratio=BOX_DARK_RATIO)


def raw_masks(bgr: np.ndarray) -> Dict[str, np.ndarray]:
    """색 임곗값만 적용한 마스크 (열기·닫기·바닥 껍질 제한 없음). 구멍은 이 마스크에서 빈 곳으로 나타난다."""
    scale = bgr.shape[1] / BASE_WIDTH
    hsv = cv2.cvtColor(cv2.GaussianBlur(bgr, (_odd(5 * scale),) * 2, 0), cv2.COLOR_BGR2HSV)
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    return {
        "red": (((h <= 5) | (h >= 172)) & (s > 110) & (v > 110)).astype(np.uint8) * 255,
        "orange": ((h >= 8) & (h <= 14) & (s > 135) & (v > 140)).astype(np.uint8) * 255,
        "lime": ((h >= 24) & (h <= 40) & (s > 40) & (s < 140) & (v > 130)).astype(np.uint8) * 255,
        "blue": ((h >= 90) & (h <= 115) & (s > 90) & (v > 70)).astype(np.uint8) * 255,
        "white": ((s < 55) & (v > 140)).astype(np.uint8) * 255,
    }


@dataclass
class Hole:
    visible: bool          # 위에서 구멍이 보이는가 (보이면 구멍이 위를 향함)
    cx: float = float("nan")
    cy: float = float("nan")
    area: int = 0
    ratio: float = 0.0     # 구멍 넓이 / 과일 덩어리 넓이


MIN_HOLE_RATIO = 0.012   # 이보다 작으면 구멍이 아니라 점 무늬로 본다
MAX_HOLE_RATIO = 0.35


def find_hole(bgr: np.ndarray, name: str, blob: np.ndarray, raw: Optional[np.ndarray] = None,
              dark_ratio: Optional[float] = None, scale: Optional[float] = None) -> Hole:
    """과일 덩어리 안에서, 과일 색이 아닌 채로 둘러싸인 가장 큰 빈 곳을 구멍으로 본다.

    blob 은 detect 가 찾은 덩어리(불리언 마스크). 구멍이 덩어리 가장자리와 닿거나 너무 작으면(점 무늬)
    구멍이 안 보이는 것으로 본다. 하양이 눕혀져 구멍이 옆을 향할 때 윗면에 점 무늬만 보이는 경우가 이에 해당한다.
    """
    if scale is None:
        scale = bgr.shape[1] / BASE_WIDTH   # 잘라낸 조각을 넘길 때는 원본 기준 scale 을 직접 준다
    if raw is None:
        raw = raw_masks(bgr)[name] > 0
    b = (blob * 255).astype(np.uint8)
    contours, _ = cv2.findContours(b, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    if not contours:
        return Hole(False)
    filled = np.zeros_like(b)
    cv2.fillPoly(filled, [max(contours, key=cv2.contourArea)], 255)          # 구멍을 메운 덩어리 윤곽
    k = _odd(5 * scale)
    interior = cv2.erode(filled, np.ones((k, k), np.uint8)) > 0              # 가장자리는 제외
    candidate = (interior & ~raw).astype(np.uint8) * 255
    candidate = cv2.morphologyEx(candidate, cv2.MORPH_OPEN, np.ones((_odd(3 * scale),) * 2, np.uint8))
    n, labels, stats, cents = cv2.connectedComponentsWithStats(candidate)
    area_blob = float((filled > 0).sum())
    best = None
    for i in range(1, n):
        a = stats[i, cv2.CC_STAT_AREA]
        if MIN_HOLE_RATIO * area_blob <= a <= MAX_HOLE_RATIO * area_blob and (best is None or a > stats[best, cv2.CC_STAT_AREA]):
            best = i
    if best is None and dark_ratio is not None:
        # 구멍 안쪽도 과일과 같은 색 범위에 들어가는 과일(노랑 블록 등): 덩어리 안에서 눈에 띄게 어두운 곳을 구멍으로 본다
        vv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)[..., 2].astype(float)
        med = float(np.median(vv[blob]))
        dark = (interior & (vv < dark_ratio * med)).astype(np.uint8) * 255
        dark = cv2.morphologyEx(dark, cv2.MORPH_OPEN, np.ones((_odd(3 * scale),) * 2, np.uint8))
        n, labels, stats, cents = cv2.connectedComponentsWithStats(dark)
        for i in range(1, n):
            a = stats[i, cv2.CC_STAT_AREA]
            if MIN_HOLE_RATIO * area_blob <= a <= MAX_HOLE_RATIO * area_blob and (best is None or a > stats[best, cv2.CC_STAT_AREA]):
                best = i
    if best is None:
        return Hole(False)
    return Hole(True, float(cents[best][0]), float(cents[best][1]), int(stats[best, cv2.CC_STAT_AREA]),
                float(stats[best, cv2.CC_STAT_AREA]) / area_blob)


def detect(bgr: np.ndarray, depth: Optional[np.ndarray]) -> Dict[str, Blob]:
    found: Dict[str, Blob] = {}
    scale = bgr.shape[1] / BASE_WIDTH
    for name, mask in color_masks(bgr).items():
        blob = _largest(mask, scale)
        if blob is None:
            continue
        ys, xs = np.nonzero(blob)
        cx, cy = float(xs.mean()), float(ys.mean())
        d = float("nan")
        if depth is not None:
            r = int(DEPTH_PATCH * scale)
            patch = depth[max(0, int(cy) - r):int(cy) + r + 1, max(0, int(cx) - r):int(cx) + r + 1]
            valid = patch[patch > 0]
            if valid.size:
                d = float(np.median(valid))
        found[name] = Blob(name, cx, cy, int(blob.sum()), d)
    return found


def detect_with_holes(bgr: np.ndarray, depth: Optional[np.ndarray] = None) -> Dict[str, "tuple"]:
    """과일별 (Blob, Hole). Hole.visible 이 True 이면 구멍이 위를 향한 것으로 본다."""
    scale = bgr.shape[1] / BASE_WIDTH
    out = {}
    for name, mask in color_masks(bgr).items():
        blob = _largest(mask, scale)
        if blob is None:
            continue
        found = detect_one(bgr, depth, name, blob)
        out[name] = (found, find_hole(bgr, name, blob))
    return out


def detect_one(bgr: np.ndarray, depth: Optional[np.ndarray], name: str, blob: np.ndarray) -> Blob:
    scale = bgr.shape[1] / BASE_WIDTH
    ys, xs = np.nonzero(blob)
    cx, cy = float(xs.mean()), float(ys.mean())
    d = float("nan")
    if depth is not None:
        r = int(DEPTH_PATCH * scale)
        patch = depth[max(0, int(cy) - r):int(cy) + r + 1, max(0, int(cx) - r):int(cx) + r + 1]
        valid = patch[patch > 0]
        if valid.size:
            d = float(np.median(valid))
    return Blob(name, cx, cy, int(blob.sum()), d)


COLORS = {"red": (0, 0, 255), "orange": (0, 140, 255), "lime": (0, 255, 160), "blue": (255, 120, 0), "white": (200, 200, 200)}


RING_INNER, RING_OUTER = 1.3, 2.0   # 구멍 반지름의 배수. 이 고리의 깊이로 과일 윗면을 잰다
RING_NEAR_PERCENTILE = 25           # 고리 중 가까운 쪽 값을 쓴다 (바닥에 걸친 픽셀을 피한다)


def ring_depth_mm(depth: np.ndarray, cx: float, cy: float, hole_area_px: float, scale: float) -> float:
    """구멍 중심 둘레 고리의 깊이 [mm]. 구멍 안은 깊이가 안 나오거나 구멍 바닥이라 윗면 높이를 이 고리로 잡는다.
    유효한 값이 없으면 nan."""
    r_hole = max(2.0, float(np.sqrt(hole_area_px / np.pi)))
    yy, xx = np.mgrid[0:depth.shape[0], 0:depth.shape[1]]
    rr = np.hypot(xx - cx, yy - cy)
    sel = (rr >= RING_INNER * r_hole) & (rr <= max(RING_OUTER * r_hole, r_hole + 4 * scale))
    vals = depth[sel & (depth > 0)]
    if vals.size < 10:
        return float("nan")
    return float(np.percentile(vals, RING_NEAR_PERCENTILE))



# 색 검증(YOLO 박스)은 fruit_color 로 옮겼다. 예전 import 경로(color_detector)가 깨지지 않게 다시 내보낸다.
from glr_camera_server.fruit_color import (ColorVerdict, Decision, FRUIT_CLASSES, FRUIT_ID, FRUIT_IDS, FRUIT_NAME_KO,  # noqa: E402,F401
                                           box_color, color_distance, combine, fit_prototypes, verify_class)
