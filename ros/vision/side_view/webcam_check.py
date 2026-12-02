"""옆보기 웹캠에서 잡은 과일의 밑구멍, 꼬챙이 끝, 어긋남, 막대 밀림을 잰다. 로봇에 접속하지 않는다.

어긋남 du = (구멍 중심의 u) - (같은 높이에서 막대 중심선의 u). 이 배치에서 화면 가로는 로봇 y 이고,
카메라 앞뒤 방향(로봇 x)은 보이지 않는다.
"""
import os
import time
from pathlib import Path

import cv2
import numpy as np
import yaml

HERE = Path(__file__).resolve().parent
MIN_FRUIT_SATURATION = 38  # 연보라 포도는 채도가 낮다. 벽·천장(20 이하)과는 갈린다

from rod_session import shift_of  # noqa: E402


def line_u(tip, low, v: float) -> float:
    """tip 과 low 를 지나는 막대 중심선의 높이 v 에서의 u."""
    return tip[0] + (v - tip[1]) * (low[0] - tip[0]) / (low[1] - tip[1])


def find_fruit_hole(bgr: np.ndarray, tip, low, half_width: int = 90):
    """막대 끝 위쪽에서 색 있는 과일 안의 어두운 둥근 구멍 중심 (u, v). 못 찾으면 None. 흰 과일은 못 찾는다."""
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    height, width = gray.shape
    center = int(line_u(tip, low, tip[1] - 60))
    x0, x1 = max(0, center - half_width), min(width, center + half_width)
    y1 = min(height, int(tip[1]) + 5)
    colored = ((hsv[:y1, x0:x1, 1] > MIN_FRUIT_SATURATION) & (hsv[:y1, x0:x1, 2] > 60)).astype(np.uint8)
    colored = cv2.morphologyEx(colored, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    count, labels, stats, _ = cv2.connectedComponentsWithStats(colored)
    if count < 2:
        return None
    largest = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    fruit = (labels == largest).astype(np.uint8)
    if fruit.sum() < 1500:
        return None
    contour = max(cv2.findContours(fruit, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0], key=cv2.contourArea)
    hull = np.zeros_like(fruit)
    cv2.fillConvexPoly(hull, cv2.convexHull(contour), 1)
    part = gray[:y1, x0:x1]
    level = 0.75 * float(np.median(part[fruit > 0]))
    dark = ((part < level) & (cv2.erode(hull, np.ones((5, 5), np.uint8)) > 0)).astype(np.uint8)
    dark = cv2.morphologyEx(dark, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    best = None
    for shape in cv2.findContours(dark, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
        area = cv2.contourArea(shape)
        if not 200 <= area <= 3000 or len(shape) < 5:
            continue
        round_hull = cv2.convexHull(shape)
        if area < 0.8 * cv2.contourArea(round_hull):
            continue
        (u, v), (a, b), _ = cv2.fitEllipse(round_hull)
        if min(a, b) < 0.45 * max(a, b):
            continue
        score = abs(u + x0 - line_u(tip, low, v))
        if best is None or score < best[0]:
            best = (score, (float(u + x0), float(v)))
    return None if best is None else best[1]


class Webcam:
    """webcam_view.py 가 쓰는 최신 화면 파일을 읽는다."""

    def __init__(self, config_path: Path = HERE / "config.yaml") -> None:
        config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
        self.frame_file = config["frame_file"]
        rod = config["marks"]["rods"][1]
        self.tip, self.low = tuple(rod["tip"]), tuple(rod["low"])

    def frame(self, timeout_s: float = 5.0) -> np.ndarray:
        """호출 뒤에 새로 쓰인 화면."""
        asked = time.time()
        while time.time() - asked < timeout_s:
            if os.path.exists(self.frame_file) and os.path.getmtime(self.frame_file) > asked:
                image = cv2.imread(self.frame_file)
                if image is not None:
                    return image
            time.sleep(0.05)
        raise RuntimeError("웹캠 영상이 멈췄습니다. FR5_WEBCAM_MARKS=side python3 webcam_view.py 를 확인하세요")

    def hole_offset(self, count: int = 5):
        """(du, 구멍 u, 구멍 v) 의 중앙값. 절반 넘게 못 찾으면 None."""
        found = [h for h in (find_fruit_hole(self.frame(), self.tip, self.low) for _ in range(count)) if h]
        if len(found) <= count // 2:
            return None
        u, v = np.median(np.array(found), axis=0)
        return float(u - line_u(self.tip, self.low, v)), float(u), float(v)

    @staticmethod
    def rod_push(reference: np.ndarray, current: np.ndarray, patch):
        """기준 화면에 비해 막대 조각이 움직인 (du, dv, 일치 점수)."""
        return shift_of(reference, current, patch, 20)
