"""D435 컬러·깊이 영상을 받아 두는 ROS 2 노드. 토픽 이름은 VisionSettings 에서 온다."""
from collections import deque
from typing import List, Optional

import cv2
import numpy as np
import rclpy
from rclpy.node import Node
from sensor_msgs.msg import Image

from settings import VisionSettings


class CameraStream(Node):
    def __init__(self, settings: VisionSettings, buffer_size: Optional[int] = None):
        super().__init__("camera_stream")
        self._settings = settings
        self.color: Optional[np.ndarray] = None  # 가장 최근 컬러 (BGR)
        self.depth: Optional[np.ndarray] = None  # 가장 최근 깊이 (uint16, mm)
        self._depth_buffer = deque(maxlen=buffer_size or settings.measure_frames)
        self.create_subscription(Image, settings.color_topic, self._on_color, 1)
        self.create_subscription(Image, settings.depth_topic, self._on_depth, 1)

    def _on_color(self, msg: Image) -> None:
        rgb = np.frombuffer(msg.data, np.uint8).reshape(msg.height, msg.width, 3)
        self.color = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)

    def _on_depth(self, msg: Image) -> None:
        self.depth = np.frombuffer(msg.data, np.uint16).reshape(msg.height, msg.width).copy()
        self._depth_buffer.append(self.depth)

    def has_frames(self) -> bool:
        return self.color is not None and self.depth is not None

    def spin_once(self, timeout_sec: float = 0.03) -> None:
        rclpy.spin_once(self, timeout_sec=timeout_sec)

    def collect_depth(self, count: int, timeout_s: Optional[float] = None) -> List[np.ndarray]:
        """깊이 프레임을 count 장 모아 돌려준다. 시간 안에 못 모으면 TimeoutError."""
        timeout_s = self._settings.grab_timeout_s if timeout_s is None else timeout_s
        self._depth_buffer.clear()
        deadline = self.get_clock().now().nanoseconds + int(timeout_s * 1e9)
        while len(self._depth_buffer) < count:
            if self.get_clock().now().nanoseconds > deadline:
                raise TimeoutError("프레임을 받지 못했습니다. 카메라 노드가 켜져 있는지 확인하세요.")
            rclpy.spin_once(self, timeout_sec=0.05)
        return list(self._depth_buffer)[-count:]
