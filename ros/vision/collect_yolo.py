#!/usr/bin/env python3
"""YOLO 학습용 사진 수집: 스캔 자세에서 박스 안 과일 10개를 찍어 yolo_dataset/images/ 에 저장한다.

실행 (카메라 노드가 켜져 있어야 함, 팔은 scan_box 자세):
  PYTHONNOUSERSITE=1 python3 collect_yolo.py

  스페이스 / s : 지금 화면 한 장 저장 (컬러만, 사람이 보는 그대로)
  q            : 종료
저장 위치는 FR5_YOLO_DIR 환경 변수로 바꾼다 (기본 ros/vision/yolo_dataset).

사진 모으는 요령: 한 장 찍고 과일 칸·방향·눕힘을 바꿔 다시 찍는다. 같은 배치를 여러 장 찍어도 학습에 도움이 거의 안 된다.
조명(낮·밤, 불 켬·끔)도 몇 가지 섞는다. 노출은 camera_exposure.sh fix 로 고정해 둔 값 그대로 찍는다.
"""
import os
import time
from pathlib import Path

import cv2
import rclpy

from camera_stream import CameraStream
from settings import VisionSettings

OUT = Path(os.environ.get("FR5_YOLO_DIR", Path(__file__).resolve().parent / "yolo_dataset")) / "images"
WINDOW = "YOLO 사진 수집"


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    count = len(list(OUT.glob("*.jpg")))
    rclpy.init()
    cfg = VisionSettings.from_env()
    stream = CameraStream(cfg)
    try:
        while not stream.has_frames():
            stream.spin_once(0.2)
        while True:
            stream.spin_once(0.03)
            frame = stream.color
            if frame is None:
                continue
            h, w = frame.shape[:2]
            size_ok = (w, h) == (cfg.color_width, cfg.color_height)
            view = frame.copy()
            if not size_ok:
                cv2.putText(view, f"{w}x{h} != {cfg.color_width}x{cfg.color_height}: 저장 안 함 (카메라를 1920x1080 으로 다시 켤 것)", (10, 70), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 255), 2)
            cv2.putText(view, f"saved {count}  (space/s: save, q: quit)", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 0), 4)
            cv2.putText(view, f"saved {count}  (space/s: save, q: quit)", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 0), 2)
            cv2.imshow(WINDOW, cv2.resize(view, None, fx=0.75, fy=0.75))
            key = cv2.waitKey(1) & 0xFF
            if key == ord("q"):
                break
            if key in (ord(" "), ord("s")) and not size_ok:
                print(f"[거부] 해상도 {w}x{h}, 기대 {cfg.color_width}x{cfg.color_height}")
            elif key in (ord(" "), ord("s")):
                path = OUT / f"box_{time.strftime('%Y%m%d_%H%M%S')}_{count:04d}.jpg"
                cv2.imwrite(str(path), frame, [cv2.IMWRITE_JPEG_QUALITY, 95])
                count += 1
                print(f"saved {path.name} (총 {count}장)")
    finally:
        cv2.destroyAllWindows()
        stream.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()
