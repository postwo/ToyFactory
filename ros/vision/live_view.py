#!/usr/bin/env python3
"""1-2: D435 실시간 화면 + 거리 표시. 원하는 높이에서 키를 눌러 측정한다.

왼쪽 컬러, 오른쪽 깊이(색이 거리). ROI 안의 깊이 중앙값을 계속 표시한다.
  m : 지금 거리에서 프레임을 모아 측정해 results/depth_noise.csv 에 기록
  s : 현재 화면 저장 (results/snap_<거리>mm.png)
  q : 종료
화면을 클릭하면 ROI 가 그 점으로 옮겨진다.

토픽·경로·ROI 크기는 환경 변수로 바꾼다 (settings.py, .env.example 참고).

실행 (카메라 노드가 켜져 있어야 함):
  PYTHONNOUSERSITE=1 python3 live_view.py
"""
import cv2
import numpy as np
import rclpy

from camera_stream import CameraStream
from depth_analysis import Roi, analyze_noise, measure_distance
from noise_log import NoiseLog
from settings import VisionSettings

WINDOW = "D435"
GOOD_VALID_RATIO = 0.8  # 이보다 낮으면 ROI 사각형을 빨갛게 표시
COLOR_OK, COLOR_BAD, COLOR_MSG = (0, 255, 0), (0, 0, 255), (255, 255, 0)


def put_text(img, text, y, color=(255, 255, 255)):
    cv2.putText(img, text, (10, y), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 0), 4)
    cv2.putText(img, text, (10, y), cv2.FONT_HERSHEY_SIMPLEX, 0.8, color, 2)


class LiveView:
    def __init__(self, settings: VisionSettings, stream: CameraStream):
        self.settings = settings
        self.stream = stream
        self.log = NoiseLog(settings.noise_csv)
        self.roi_center = [300, 400]
        self.message = ""

    # ── 입력 ──
    def _on_mouse(self, event, x, y, *_):
        if event == cv2.EVENT_LBUTTONDOWN:
            width = self.stream.color.shape[1]  # 컬러·깊이를 나란히 그리므로 폭으로 나눈 나머지가 컬러 쪽 좌표
            self.roi_center[:] = [x % width, y]

    # ── 그리기 ──
    def _depth_image(self) -> np.ndarray:
        depth = self.stream.depth
        scale = self.settings.depth_view_divisor
        view = cv2.applyColorMap(np.clip(depth / scale, 0, 255).astype(np.uint8), cv2.COLORMAP_JET)
        view[depth == 0] = 0
        return view

    def _compose(self, roi: Roi, dist: float, valid_ratio: float) -> np.ndarray:
        color_img = self.stream.color.copy()
        depth_img = self._depth_image()
        box_color = COLOR_OK if valid_ratio > GOOD_VALID_RATIO else COLOR_BAD
        for img in (color_img, depth_img):
            cv2.rectangle(img, (roi.x0, roi.y0), (roi.x0 + roi.size, roi.y0 + roi.size), box_color, 2)
        dist_text = "no depth" if np.isnan(dist) else f"{dist / 10:.1f} cm"
        put_text(color_img, f"dist {dist_text}  valid {valid_ratio * 100:.0f}%", 30, box_color)
        put_text(color_img, "m:measure s:save q:quit (click=move ROI)", color_img.shape[0] - 20)
        if self.message:
            put_text(depth_img, self.message, 30, COLOR_MSG)
        return np.hstack([color_img, depth_img])

    # ── 동작 ──
    def _save_snapshot(self, image: np.ndarray, dist: float) -> None:
        self.settings.results_dir.mkdir(parents=True, exist_ok=True)
        path = self.settings.results_dir / f"snap_{dist:.0f}mm.png"
        cv2.imwrite(str(path), image)
        self.message = f"saved {path.name}"

    def _measure(self, roi: Roi) -> None:
        frames = self.stream.collect_depth(self.settings.measure_frames)
        result = analyze_noise(frames, roi)
        self.log.append("live", result, roi.size, len(frames))
        self.message = f"{result.dist_mm / 10:.1f}cm tn {result.temporal_mm:.2f} sn {result.spatial_mm:.2f}mm"
        print(self.message, flush=True)

    def run(self) -> None:
        cv2.namedWindow(WINDOW)
        cv2.setMouseCallback(WINDOW, self._on_mouse)
        while True:
            self.stream.spin_once()
            if not self.stream.has_frames():
                continue
            roi = Roi(*self.roi_center, self.settings.roi_size)
            dist, valid_ratio = measure_distance(self.stream.depth, roi)
            image = self._compose(roi, dist, valid_ratio)
            cv2.imshow(WINDOW, image)
            key = cv2.waitKey(1) & 0xFF
            if key == ord("q"):
                break
            if key == ord("s") and not np.isnan(dist):
                self._save_snapshot(image, dist)
            if key == ord("m"):
                self._measure(roi)
        cv2.destroyAllWindows()


def main():
    settings = VisionSettings.from_env()
    rclpy.init()
    stream = CameraStream(settings)
    try:
        LiveView(settings, stream).run()
    finally:
        stream.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()
