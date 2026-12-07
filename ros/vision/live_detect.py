#!/usr/bin/env python3
"""카메라를 켜 놓고 YOLO 종류 판별 + 색 검증 결과를 화면에 실시간으로 그려 사람이 눈으로 확인하는 창. 아무것도 저장하지 않는다
(s 를 눌렀을 때만 results/ 에 한 장 저장).

실행 (카메라 노드가 켜져 있어야 함. ultralytics 가 있는 가상환경 파이썬으로):
  source /opt/ros/humble/setup.bash && ROS_DOMAIN_ID=1 ~/venvs/yolo/bin/python live_detect.py [가중치.pt]

화면: 박스 색 = 검증 상태 (초록 ok, 노랑 warn, 하늘 corrected, 빨강 uncertain).
      글자 = 최종 종류 신뢰도 / 색으로 본 종류 (다르면 표시).
  s : 지금 화면 한 장 저장   q : 종료
가중치 기본값: 환경 변수 GLR_YOLO_MODEL, 없으면 runs/fruit10_v2/weights/best.pt. YOLO 신뢰도 기준은 FR5_YOLO_CONF(기본 0.4).
"""
import os
import sys
import time

import cv2
import numpy as np
import rclpy
from PIL import Image, ImageDraw, ImageFont

from camera_server_path import ensure_camera_server_on_path
from camera_stream import CameraStream
from settings import VisionSettings

ensure_camera_server_on_path()
from glr_camera_server.fruit_color import FruitCatalog, default_config  # noqa: E402
from glr_camera_server.yolo_detector import YoloDetector  # noqa: E402

WINDOW = "YOLO + 색 검증 (q 종료, s 저장)"
STATUS_COLOR = {"ok": (0, 200, 0), "warn": (0, 215, 255), "corrected": (255, 200, 0), "uncertain": (0, 0, 255)}  # BGR
FONT_CANDIDATES = ("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
                   "/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf")


def find_font(size: int) -> ImageFont.FreeTypeFont:
    for path in FONT_CANDIDATES:
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
    raise FileNotFoundError("한글 글꼴을 못 찾았다: " + ", ".join(FONT_CANDIDATES))


def draw_labeled_box(d: ImageDraw.ImageDraw, box, rgb, text: str, font) -> None:
    """검출 상자와 그 위의 이름표."""
    x0, y0 = box[0], box[1]
    d.rectangle(tuple(box), outline=rgb, width=4)
    d.text((x0 + 4, max(0, y0 - 40)), text, fill=rgb, font=font, stroke_width=3, stroke_fill=(0, 0, 0))


class LiveDetectionView:
    """프레임 한 장에서 검출 → 색 검증 → 판정 → 그림. 화면 없이도(draw 만) 시험할 수 있게 계산과 표시를 나눴다."""

    def __init__(self, detector, verifier, policy, font: ImageFont.FreeTypeFont) -> None:
        self.detector, self.verifier, self.policy, self.font = detector, verifier, policy, font

    def analyze(self, bgr: np.ndarray) -> list:
        out = []
        for yb in self.detector.detect(bgr):
            verdict = self.verifier.verify(bgr, yb.box, yb.name)
            out.append((yb, verdict, self.policy.decide(yb.name, yb.conf, verdict)))
        return sorted(out, key=lambda t: t[0].box[0])

    def draw(self, bgr: np.ndarray, results: list) -> np.ndarray:
        img = Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
        d = ImageDraw.Draw(img)
        for yb, verdict, dec in results:
            color = STATUS_COLOR[dec.status]
            rgb = (color[2], color[1], color[0])
            text = f"{dec.fruit or '?'} {yb.conf:.2f}"
            if not verdict.agrees:
                text += f" / 색:{verdict.color_class}"
            draw_labeled_box(d, yb.box, rgb, text, self.font)
        return cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)


def main() -> None:
    settings = VisionSettings.from_env()
    model = sys.argv[1] if len(sys.argv) > 1 else str(settings.yolo_weights)
    conf = settings.yolo_conf
    cfg = default_config()
    view = LiveDetectionView(YoloDetector(model, conf), cfg.verifier(), cfg.policy(), find_font(34))
    settings = VisionSettings.from_env()
    rclpy.init()
    stream = CameraStream(settings)
    print(f"가중치 {model}, 신뢰도 {conf}, 색 기준 {cfg.path}")
    try:
        while not stream.has_frames():
            stream.spin_once(0.2)
        last_print = 0.0
        while True:
            stream.spin_once(0.01)
            frame = stream.color
            if frame is None:
                continue
            results = view.analyze(frame)
            shown = view.draw(frame, results)
            cv2.imshow(WINDOW, cv2.resize(shown, None, fx=0.6, fy=0.6))
            if time.time() - last_print > 1.0:       # 터미널에도 1초마다 요약
                last_print = time.time()
                print(" | ".join(f"{d.fruit or '?'}({d.status})" for _, _, d in results) or "(검출 없음)")
            key = cv2.waitKey(1) & 0xFF
            if key == ord("q"):
                break
            if key == ord("s"):
                path = settings.results_dir / f"live_{time.strftime('%Y%m%d_%H%M%S')}.jpg"
                settings.results_dir.mkdir(parents=True, exist_ok=True)
                cv2.imwrite(str(path), shown)
                print("저장", path)
    finally:
        cv2.destroyAllWindows()
        stream.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()
