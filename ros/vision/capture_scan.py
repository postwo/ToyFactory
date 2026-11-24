#!/usr/bin/env python3
"""스캔 자세에서 컬러·깊이 한 장을 저장한다 (results/<이름>_color.png, _depth.npy).

실행 (카메라 노드가 켜져 있어야 함):
  PYTHONNOUSERSITE=1 python3 capture_scan.py scan_top
"""
import sys

from camera_session import CameraSession
from scan_store import ScanStore
from settings import VisionSettings


def main() -> None:
    name = sys.argv[1] if len(sys.argv) > 1 else "scan"
    settings = VisionSettings.from_env()
    with CameraSession(settings) as cam:
        color, depth = cam.snapshot()
    ScanStore(settings.results_dir).save(name, color, depth)
    print(f"saved {name}_color.png, {name}_depth.npy")


if __name__ == "__main__":
    main()
