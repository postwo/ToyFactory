"""한 프레임(컬러 + 정렬된 깊이)에서 과일 목록을 뽑는 파이프라인 (ROS 와 무관한 순수 Python).

색 검출(color_detector) → 깊이로 카메라 기준 3D → '물체 − TCP' 상대 위치 [m] → 구멍 위치(구멍 둘레 깊이).
YOLO 검출기(yolo_detector.YoloDetector 와 같은 .detect(bgr))를 주면 그쪽으로 간다: YOLO 박스·종류 → 색 검증(verify_class + combine)
→ 박스 가운데 깊이로 3D → 박스 안 어두운 곳을 구멍으로. 안 주면 예전 색 검출 경로를 쓴다.
"""
import math
from dataclasses import dataclass, field
from typing import Any

import cv2
import numpy as np

from glr_camera_server.color_detector import (BASE_WIDTH, BOX_DARK_RATIO, COLORS, FRUIT_ID, detect_with_holes,
                                              find_hole, ring_depth_mm)
from glr_camera_server.fruit_color import ColorPolicy, FruitColorVerifier, default_config
from glr_camera_server.geometry import Intrinsics, TcpInCamera

MIN_RANGE_M, MAX_RANGE_M = 0.15, 1.2   # 이 밖의 깊이는 오검출로 본다 (D435 최소 거리 약 17 cm)


@dataclass
class Detected:
    name: str
    pixel: tuple[float, float]
    area_px: int
    depth_mm: float
    position_m: np.ndarray                 # TCP 기준(보정이 있으면) 또는 카메라 기준 상대 위치
    hole_visible: bool = False
    hole_pixel: tuple[float, float] | None = None
    hole_position_m: np.ndarray | None = None
    confidence: float = 1.0
    yolo_class: str = ''                   # YOLO 경로: YOLO 가 말한 종류(영어 ID)
    color_class: str = ''                  # YOLO 경로: 색으로 본 가장 가까운 종류(영어 ID)
    status: str = ''                       # YOLO 경로: ok | warn | corrected | uncertain (색 경로는 빈 문자열)
    extra: dict[str, Any] = field(default_factory=dict)


class PerceptionPipeline:
    def __init__(self, intrinsics: Intrinsics, tcp: TcpInCamera, process_width: int = 0, yolo=None,
                 verifier: FruitColorVerifier | None = None, policy: ColorPolicy | None = None) -> None:
        self.k, self.tcp, self.process_width, self.yolo = intrinsics, tcp, process_width, yolo
        # YOLO 경로에서만 쓴다. 안 주면 fruit_colors.yaml 에서 만든 기본 객체 (시험에서는 직접 넣어 바꿀 수 있다)
        self.verifier = verifier or (default_config().verifier() if yolo is not None else None)
        self.policy = policy or (default_config().policy() if yolo is not None else None)

    def process(self, bgr: np.ndarray, depth: np.ndarray) -> list[Detected]:
        """bgr 와 depth 는 같은 크기(깊이가 컬러에 정렬됨). process_width 가 있으면 줄여서 처리한다 (빠르지만 덜 정밀).
        YOLO 경로는 원본 크기로 처리한다(기준 색·YOLO 입력이 원본 기준)."""
        if self.yolo is not None:
            return self.process_yolo(bgr, depth)
        native_w = bgr.shape[1]
        k = self.k
        if self.process_width and self.process_width != native_w:
            h = int(round(bgr.shape[0] * self.process_width / native_w))
            bgr = cv2.resize(bgr, (self.process_width, h), interpolation=cv2.INTER_AREA)
            depth = cv2.resize(depth, (self.process_width, h), interpolation=cv2.INTER_NEAREST)
            k = k.scaled(self.process_width)
        scale = bgr.shape[1] / BASE_WIDTH
        out: list[Detected] = []
        for name, (blob, hole) in detect_with_holes(bgr, depth).items():
            if not math.isfinite(blob.depth_mm):
                continue
            p_cam = k.point(blob.cx, blob.cy, blob.depth_mm)
            if not MIN_RANGE_M <= p_cam[2] <= MAX_RANGE_M:
                continue
            d = Detected(name, (blob.cx, blob.cy), blob.area, blob.depth_mm, self.tcp.relative(p_cam))
            if hole.visible and name != 'red':          # 빨강은 구멍(어두운 고무 마개)을 아직 못 찾는다
                ring = ring_depth_mm(depth, hole.cx, hole.cy, hole.area, scale)
                if math.isfinite(ring) and MIN_RANGE_M <= ring / 1000.0 <= MAX_RANGE_M:
                    d.hole_visible, d.hole_pixel = True, (hole.cx, hole.cy)
                    d.hole_position_m = self.tcp.relative(k.point(hole.cx, hole.cy, ring))
            out.append(d)
        return out


    def process_yolo(self, bgr: np.ndarray, depth: np.ndarray) -> list[Detected]:
        if depth.shape[:2] != bgr.shape[:2]:
            depth = cv2.resize(depth, (bgr.shape[1], bgr.shape[0]), interpolation=cv2.INTER_NEAREST)
        k = self.k if self.k.width == bgr.shape[1] else self.k.scaled(bgr.shape[1])
        scale = bgr.shape[1] / BASE_WIDTH
        out: list[Detected] = []
        for yb in self.yolo.detect(bgr):
            if yb.name not in FRUIT_ID:
                continue
            x0, y0, x1, y1 = (int(round(v)) for v in yb.box)
            x0, y0, x1, y1 = max(0, x0), max(0, y0), min(bgr.shape[1], x1), min(bgr.shape[0], y1)
            if x1 - x0 < 8 or y1 - y0 < 8:
                continue
            verdict = self.verifier.verify(bgr, (x0, y0, x1, y1), yb.name)
            dec = self.policy.decide(yb.name, yb.conf, verdict)
            cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
            # 박스 가운데 구멍 쪽은 깊이가 비니, 박스 안쪽 60 % 에서 가까운 쪽(윗면) 값을 쓴다
            mx, my = int(0.2 * (x1 - x0)), int(0.2 * (y1 - y0))
            patch = depth[y0 + my:y1 - my, x0 + mx:x1 - mx]
            valid = patch[patch > 0]
            if valid.size < 20:
                continue
            d_mm = float(np.percentile(valid, 25))
            p_cam = k.point(cx, cy, d_mm)
            if not MIN_RANGE_M <= p_cam[2] <= MAX_RANGE_M:
                continue
            final_id = FRUIT_ID[dec.fruit] if dec.fruit else FRUIT_ID[yb.name]
            d = Detected(final_id, (cx, cy), (x1 - x0) * (y1 - y0), d_mm, self.tcp.relative(p_cam),
                         confidence=yb.conf, yolo_class=FRUIT_ID[yb.name], color_class=FRUIT_ID[verdict.color_class],
                         status=dec.status, extra={'box': (x0, y0, x1, y1), 'color_ok': verdict.agrees})
            # 구멍은 박스 주변 조각에서만 찾는다 (전체 1080p 에서 하면 느리다)
            pad = int(0.1 * max(x1 - x0, y1 - y0))
            ox, oy = max(0, x0 - pad), max(0, y0 - pad)
            sub, sub_depth = bgr[oy:min(bgr.shape[0], y1 + pad), ox:min(bgr.shape[1], x1 + pad)], \
                depth[oy:min(bgr.shape[0], y1 + pad), ox:min(bgr.shape[1], x1 + pad)]
            blob = np.zeros(sub.shape[:2], bool)
            blob[y0 + my // 2 - oy:y1 - my // 2 - oy, x0 + mx // 2 - ox:x1 - mx // 2 - ox] = True
            hole = find_hole(sub, yb.name, blob, raw=np.zeros(sub.shape[:2], bool), dark_ratio=BOX_DARK_RATIO, scale=scale)
            if hole.visible:
                ring = ring_depth_mm(sub_depth, hole.cx, hole.cy, hole.area, scale)
                # 둘레 깊이가 안 읽혀도 화면 위치는 남긴다 (좌표를 윗면 깊이로 계산할 수 있게)
                d.extra['hole_px'] = (hole.cx + ox, hole.cy + oy)
                d.extra['hole_depth_mm'] = float(ring) if math.isfinite(ring) else None
                if math.isfinite(ring) and MIN_RANGE_M <= ring / 1000.0 <= MAX_RANGE_M:
                    hx, hy = hole.cx + ox, hole.cy + oy
                    d.hole_visible, d.hole_pixel = True, (hx, hy)
                    d.hole_position_m = self.tcp.relative(k.point(hx, hy, ring))
            out.append(d)
        return out


def draw_overlay(bgr: np.ndarray, dets: list[Detected], width: int = 640) -> np.ndarray:
    """디버그용 표시 그림 (줄여서 그린다)."""
    r = width / bgr.shape[1]
    img = cv2.resize(bgr, (width, int(bgr.shape[0] * r)), interpolation=cv2.INTER_AREA)
    for d in dets:
        c = COLORS.get(d.name, (255, 255, 255))
        u, v = int(d.pixel[0] * r), int(d.pixel[1] * r)
        cv2.circle(img, (u, v), 14, c, 2)
        cv2.putText(img, d.name + (' ' + d.status if d.status else '') + (' hole' if d.hole_visible else ''), (u - 20, v - 18), cv2.FONT_HERSHEY_SIMPLEX, 0.5, c, 2)
        if d.hole_pixel is not None:
            cv2.drawMarker(img, (int(d.hole_pixel[0] * r), int(d.hole_pixel[1] * r)), c, cv2.MARKER_CROSS, 10, 2)
    return img
