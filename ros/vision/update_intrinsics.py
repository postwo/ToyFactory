#!/usr/bin/env python3
"""지금 카메라 해상도의 내부값(fx, fy, cx, cy)을 읽어 handeye.json 의 intrinsics_by_width 에 추가한다.

회전 R_tc 와 카메라 위치 t_c 는 해상도와 무관하므로 건드리지 않는다.
실행 (카메라 노드가 켜져 있어야 함):  PYTHONNOUSERSITE=1 python3 update_intrinsics.py
camera_info 토픽은 FR5_CAMERA_INFO_TOPIC, 보정 파일은 GLR_HANDEYE 로 바꾼다.
"""
import time

import rclpy
from rclpy.node import Node
from sensor_msgs.msg import CameraInfo

from handeye import HandEye
from settings import VisionSettings

TIMEOUT_S = 10


def read_camera_info(topic: str, timeout_s: float = TIMEOUT_S):
    rclpy.init()
    node = Node("update_intrinsics")
    got = {}
    node.create_subscription(CameraInfo, topic, lambda m: got.update(m=m), 1)
    t0 = time.time()
    try:
        while "m" not in got and time.time() - t0 < timeout_s:
            rclpy.spin_once(node, timeout_sec=0.2)
    finally:
        node.destroy_node()
        rclpy.shutdown()
    return got.get("m")


def main() -> None:
    settings = VisionSettings.from_env()
    m = read_camera_info(settings.camera_info_topic)
    if m is None:
        raise SystemExit(f"camera_info 를 받지 못했습니다: {settings.camera_info_topic}")
    k = {"fx": m.k[0], "fy": m.k[4], "cx": m.k[2], "cy": m.k[5]}
    HandEye.record_intrinsics(settings.handeye_path, m.width, k)
    print(f"폭 {m.width}x{m.height} 내부값 저장:", k)


if __name__ == "__main__":
    main()
