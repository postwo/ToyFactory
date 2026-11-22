#!/usr/bin/env python3
"""스캔 자세 맞추기: 예전에 찍은 사진의 윤곽선을 지금 화면 위에 겹쳐 보여 주고, 거리도 같이 보여 준다.

팔을 손으로 옮기면서 윤곽선(청록색)이 지금 화면의 틀·손가락·과일과 겹치도록, 그리고 거리 숫자가
목표 거리와 같아지도록 맞춘다. 맞으면 s 로 사진을 찍거나 터미널에서 pose_tool save 로 자세를 저장한다.

  클릭 : 거리를 재는 ROI 를 그 점으로 옮김
  g    : 윤곽선 켜기/끄기
  s    : 현재 화면 저장 (results/align_<시각>.png)
  q    : 종료

실행 (카메라 노드가 켜져 있어야 함):
  PYTHONNOUSERSITE=1 python3 scan_align.py                      # 기본 results/snap_455mm.png
  PYTHONNOUSERSITE=1 python3 scan_align.py results/snap_458mm.png
목표 거리는 파일 이름의 숫자(455mm → 45.5cm)에서 읽는다.
"""
import re
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import rclpy

from camera_stream import CameraStream
from depth_analysis import Roi, measure_distance
from settings import VisionSettings

WINDOW = "scan_align"
COLOR_EDGE, COLOR_OK, COLOR_BAD, COLOR_MSG = (255, 255, 0), (0, 255, 0), (0, 0, 255), (0, 255, 255)
TOLERANCE_MM = 10  # 목표 거리와 이만큼 안이면 초록


def put_text(img, text, y, color=(255, 255, 255)):
    cv2.putText(img, text, (10, y), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 0), 4)
    cv2.putText(img, text, (10, y), cv2.FONT_HERSHEY_SIMPLEX, 0.8, color, 2)


def load_reference_edges(path: Path, width: int):
    """저장된 snap_*.png 의 왼쪽 컬러 절반에서 윤곽선 마스크를 만든다 (글자·초록 ROI 상자는 지움)."""
    image = cv2.imread(str(path))
    if image is None:
        raise FileNotFoundError(f"사진을 읽지 못했습니다: {path}")
    color = image[:, :width]
    edges = cv2.Canny(cv2.GaussianBlur(color, (5, 5), 0), 60, 140)
    b, g, r = cv2.split(color.astype(np.int16))
    green_box = (g > 200) & (b < 90) & (r < 90)  # ROI 상자와 거리 글자
    edges[cv2.dilate(green_box.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0] = 0
    edges[:45] = 0   # 위쪽 글자 줄
    edges[-40:] = 0  # 아래쪽 안내 글자 줄
    return cv2.dilate(edges, np.ones((2, 2), np.uint8)) > 0


class ScanAlign:
    def __init__(self, settings: VisionSettings, stream: CameraStream, ref_path: Path):
        self.settings = settings
        self.stream = stream
        self.edges = load_reference_edges(ref_path, width=848 // 1)
        match = re.search(r"(\d+)mm", ref_path.name)
        self.target_mm = float(match.group(1)) if match else float("nan")
        self.ref_name = ref_path.name
        self.roi_center = [380, 357]  # snap_455mm 에서 쓴 ROI 위치 근처
        self.show_edges = True
        self.message = ""

    def _on_mouse(self, event, x, y, *_):
        if event == cv2.EVENT_LBUTTONDOWN:
            self.roi_center[:] = [x, y]

    def _compose(self) -> np.ndarray:
        img = self.stream.color.copy()
        h, w = img.shape[:2]
        if self.show_edges and self.edges.shape[:2] == (h, w):
            img[self.edges] = COLOR_EDGE
        roi = Roi(*self.roi_center, self.settings.roi_size)
        dist, ratio = measure_distance(self.stream.depth, roi)
        ok = not np.isnan(dist) and not np.isnan(self.target_mm) and abs(dist - self.target_mm) <= TOLERANCE_MM
        box = COLOR_OK if ok else COLOR_BAD
        cv2.rectangle(img, (roi.x0, roi.y0), (roi.x0 + roi.size, roi.y0 + roi.size), box, 2)
        now = "no depth" if np.isnan(dist) else f"{dist / 10:.1f} cm"
        target = "?" if np.isnan(self.target_mm) else f"{self.target_mm / 10:.1f} cm"
        put_text(img, f"now {now}   target {target} ({self.ref_name})", 30, box)
        if not np.isnan(dist) and not np.isnan(self.target_mm):
            diff = (dist - self.target_mm) / 10
            put_text(img, f"{'lower' if diff > 0 else 'raise'} {abs(diff):.1f} cm" if not ok else "height OK", 62, box)
        put_text(img, "click=move ROI  g:edges  s:save  q:quit", h - 20)
        if self.message:
            put_text(img, self.message, h - 55, COLOR_MSG)
        return img

    def run(self) -> None:
        cv2.namedWindow(WINDOW)
        cv2.setMouseCallback(WINDOW, self._on_mouse)
        while True:
            self.stream.spin_once()
            if not self.stream.has_frames():
                continue
            image = self._compose()
            cv2.imshow(WINDOW, image)
            key = cv2.waitKey(1) & 0xFF
            if key == ord("q"):
                break
            if key == ord("g"):
                self.show_edges = not self.show_edges
            if key == ord("s"):
                self.settings.results_dir.mkdir(parents=True, exist_ok=True)
                path = self.settings.results_dir / f"align_{time.strftime('%H%M%S')}.png"
                cv2.imwrite(str(path), image)
                self.message = f"saved {path.name}"
        cv2.destroyAllWindows()


def main():
    settings = VisionSettings.from_env()
    ref = Path(sys.argv[1]) if len(sys.argv) > 1 else settings.results_dir / "snap_455mm.png"
    rclpy.init()
    stream = CameraStream(settings)
    try:
        ScanAlign(settings, stream, ref).run()
    finally:
        stream.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()
