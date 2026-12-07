"""D435 컬러·깊이 영상을 받아 두는 ROS 2 노드. 토픽 이름은 VisionSettings 에서 온다.

settings.compressed 이면 압축 토픽으로 받는다 (컬러 JPEG, 깊이 PNG 무손실). 원본 영상은 네트워크로 다 넘어오지 않는다.
"""
from collections import deque
from typing import List, Optional

import cv2
import numpy as np
import rclpy
from rclpy.node import Node
from sensor_msgs.msg import CompressedImage, Image

from settings import VisionSettings

DEPTH_HEADER_BYTES = 12   # compressed_depth_image_transport 가 PNG 앞에 붙이는 설정 머리말


class CameraStream(Node):
    def __init__(self, settings: VisionSettings, buffer_size: Optional[int] = None):
        super().__init__("camera_stream")
        self._settings = settings
        self.color: Optional[np.ndarray] = None  # 가장 최근 컬러 (BGR)
        self.depth: Optional[np.ndarray] = None  # 가장 최근 깊이 (uint16, mm)
        self._depth_buffer = deque(maxlen=buffer_size or settings.measure_frames)
        if settings.compressed:
            self.create_subscription(CompressedImage, settings.color_topic + "/compressed", self._on_color_compressed, 1)
            self.create_subscription(CompressedImage, settings.depth_topic + "/compressedDepth", self._on_depth_compressed, 1)
        else:
            self.create_subscription(Image, settings.color_topic, self._on_color, 1)
            self.create_subscription(Image, settings.depth_topic, self._on_depth, 1)

    def _on_color(self, msg: Image) -> None:
        rgb = np.frombuffer(msg.data, np.uint8).reshape(msg.height, msg.width, 3)
        self.color = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)

    def _on_depth(self, msg: Image) -> None:
        self.depth = np.frombuffer(msg.data, np.uint16).reshape(msg.height, msg.width).copy()
        self._depth_buffer.append(self.depth)

    def _on_color_compressed(self, msg: CompressedImage) -> None:
        self.color = cv2.imdecode(np.frombuffer(msg.data, np.uint8), cv2.IMREAD_COLOR)   # BGR

    def _on_depth_compressed(self, msg: CompressedImage) -> None:
        if not msg.format.startswith("16UC1"):
            raise ValueError(f"깊이 압축 형식이 16UC1 이 아닙니다: {msg.format}")
        self.depth = cv2.imdecode(np.frombuffer(msg.data, np.uint8, offset=DEPTH_HEADER_BYTES), cv2.IMREAD_UNCHANGED)
        self._depth_buffer.append(self.depth)

    def has_frames(self) -> bool:
        return self.color is not None and self.depth is not None

    def recent_depth(self, count: Optional[int] = None) -> List[np.ndarray]:
        """지금까지 받아 둔 최근 깊이 (오래된 것부터). count 가 없으면 버퍼 전부."""
        frames = list(self._depth_buffer)
        return frames if count is None else frames[-count:]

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
