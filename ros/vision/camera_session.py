"""카메라 노드 구독을 한 번에 열고 닫는 컨텍스트 매니저. 스크립트마다 되풀이하던 rclpy 시작·종료 코드를 모았다.

    with CameraSession(settings) as cam:
        color, depth = cam.snapshot()
"""
from typing import Callable, Optional, Tuple

import numpy as np

from camera_stream import CameraStream
from settings import VisionSettings


class CameraSession:
    def __init__(self, settings: VisionSettings, stream_factory: Optional[Callable[[VisionSettings], CameraStream]] = None,
                 rclpy_module=None) -> None:
        self.settings = settings
        self._factory = stream_factory or CameraStream
        self._rclpy = rclpy_module
        self.stream: Optional[CameraStream] = None
        self._owns_rclpy = False

    def __enter__(self) -> "CameraSession":
        if self._rclpy is None:
            import rclpy
            self._rclpy = rclpy
        if not self._rclpy.ok():
            self._rclpy.init()
            self._owns_rclpy = True
        self.stream = self._factory(self.settings)
        return self

    def __exit__(self, *exc) -> None:
        if self.stream is not None:
            self.stream.destroy_node()
            self.stream = None
        if self._owns_rclpy:
            self._rclpy.shutdown()

    def wait_for_frames(self, poll_s: float = 0.2) -> None:
        while not self.stream.has_frames():
            self.stream.spin_once(poll_s)

    def warm_up(self, frames: int = 10, poll_s: float = 0.1) -> None:
        """노출이 안정되도록 몇 프레임 흘려보낸다."""
        for _ in range(frames):
            self.stream.spin_once(poll_s)

    def snapshot(self, warm_up_frames: int = 10) -> Tuple[np.ndarray, np.ndarray]:
        self.wait_for_frames()
        self.warm_up(warm_up_frames)
        return self.stream.color, self.stream.depth
