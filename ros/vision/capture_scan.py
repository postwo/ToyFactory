#!/usr/bin/env python3
"""스캔 자세에서 컬러·깊이 한 장을 저장한다 (results/scan_<이름>_color.png, _depth.npy).

실행 (카메라 노드가 켜져 있어야 함):
  PYTHONNOUSERSITE=1 python3 capture_scan.py scan_top
"""
import sys

import cv2
import numpy as np
import rclpy

from camera_stream import CameraStream
from settings import VisionSettings


def main():
    name = sys.argv[1] if len(sys.argv) > 1 else "scan"
    settings = VisionSettings.from_env()
    settings.results_dir.mkdir(parents=True, exist_ok=True)
    rclpy.init()
    stream = CameraStream(settings)
    try:
        while not stream.has_frames():
            stream.spin_once(0.2)
        for _ in range(10):  # 노출이 안정되도록 몇 프레임 흘려보낸다
            stream.spin_once(0.1)
        cv2.imwrite(str(settings.results_dir / f"{name}_color.png"), stream.color)
        np.save(settings.results_dir / f"{name}_depth.npy", stream.depth)
        print(f"saved {name}_color.png, {name}_depth.npy")
    finally:
        stream.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()
