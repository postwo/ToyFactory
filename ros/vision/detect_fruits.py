#!/usr/bin/env python3
"""스캔 사진 한 장에서 과일 5개(주황, 연두, 하양, 파랑, 빨강)의 화면 위치와 깊이를 찾는다.

색(HSV)으로 덩어리를 찾아 가장 큰 것을 그 과일로 본다. 하양은 틀 벽도 하얘서, 갈색 바닥(골판지)의
볼록 껍질 안쪽에서 가는 선(벽)을 지운 덩어리만 인정한다.

사용:
  python3 detect_fruits.py scan_top          # results/scan_top_color.png, _depth.npy 를 읽음
결과: results/scan_top_fruits.png (표시 그림), 터미널에 이름, 중심 픽셀, 깊이(mm), 넓이(px)

색 범위는 갈색 골판지 바닥에서 시험한 값이다. 조명이나 노출이 바뀌면 다시 맞춰야 한다.
"""
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Optional

import cv2
import numpy as np

from settings import VisionSettings

BASE_WIDTH = 848  # 아래 크기 값(px)은 폭 848 기준이다. 더 큰 사진에서는 그만큼 키운다.
MIN_AREA_PX = 250
DEPTH_PATCH = 5  # 중심 주변 이 반지름(px) 안의 깊이 중앙값을 쓴다


def _odd(n: float) -> int:
    n = max(1, int(round(n)))
    return n if n % 2 else n + 1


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


COLORS = {"red": (0, 0, 255), "orange": (0, 140, 255), "lime": (0, 255, 160), "blue": (255, 120, 0), "white": (200, 200, 200)}


def main():
    name = sys.argv[1] if len(sys.argv) > 1 else "scan_top"
    results = VisionSettings.from_env().results_dir
    bgr = cv2.imread(str(results / f"{name}_color.png"))
    depth_path = results / f"{name}_depth.npy"
    depth = np.load(depth_path) if depth_path.exists() else None
    if bgr is None:
        raise SystemExit(f"사진이 없습니다: {results / (name + '_color.png')}")
    found = detect(bgr, depth)
    out = bgr.copy()
    for b in found.values():
        c = COLORS[b.name]
        z = out.shape[1] / BASE_WIDTH
        cv2.circle(out, (int(b.cx), int(b.cy)), int(18 * z), c, 2)
        cv2.drawMarker(out, (int(b.cx), int(b.cy)), c, cv2.MARKER_CROSS, int(14 * z), 2)
        cv2.putText(out, b.name, (int(b.cx - 20 * z), int(b.cy - 24 * z)), cv2.FONT_HERSHEY_SIMPLEX, 0.6 * z, (0, 0, 0), 4)
        cv2.putText(out, b.name, (int(b.cx - 20 * z), int(b.cy - 24 * z)), cv2.FONT_HERSHEY_SIMPLEX, 0.6 * z, c, 2)
    cv2.imwrite(str(results / f"{name}_fruits.png"), out)
    (results / f"{name}_fruits.json").write_text(json.dumps({k: vars(v) for k, v in found.items()}, indent=1))
    for key in ("orange", "lime", "white", "blue", "red"):
        b = found.get(key)
        print(f"{key:7s}", "못 찾음" if b is None else f"픽셀 ({b.cx:6.1f}, {b.cy:6.1f})  깊이 {b.depth_mm:6.0f} mm  넓이 {b.area} px")


if __name__ == "__main__":
    main()
