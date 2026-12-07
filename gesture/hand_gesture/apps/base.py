"""카메라 화면을 보며 도는 프로그램의 공통 뼈대.

카메라·창 열기, 프레임 반복, q 종료, 카메라가 끊겼을 때 알림은 여기서 한 번만 처리함.
하위 클래스는 프레임 하나를 처리하는 step()과 필요한 훅만 채우면 됨.
"""
import logging
from abc import ABC, abstractmethod
from contextlib import ExitStack

from ..camera import create_camera
from ..visualize import Overlay, Window

log = logging.getLogger("hand_gesture")


class CameraApp(ABC):
    window_title = "app"

    def __init__(self, config):
        self.config = config
        self.overlay = Overlay()

    def open_resources(self, stack):
        """카메라보다 먼저 열 자원을 stack.enter_context로 등록 (모델 불러오기, 파일 열기).

        여기서 실패하면 카메라를 열기 전에 끝남."""

    @abstractmethod
    def step(self, frame):
        """프레임 하나를 처리하고 frame.image 위에 화면 표시를 그림."""

    def on_key(self, key, frame):
        """q 말고 눌린 키 ('' 이면 안 눌림)."""

    def on_stop(self, camera):
        """q, 창 닫기, Ctrl+C, 오류 어느 쪽으로 끝나도 마지막에 한 번 불림."""

    def run(self):
        with ExitStack() as stack:
            self.open_resources(stack)
            camera = stack.enter_context(create_camera(self.config.camera))
            window = stack.enter_context(Window(self.window_title))
            log.info("카메라 %dx%d @ %.0ffps", *camera.actual_settings)
            try:
                self._loop(camera, window)
            finally:
                self.on_stop(camera)

    def _loop(self, camera, window):
        for frame in camera:
            self.step(frame)
            key = window.show(frame.image)
            if key == "q":
                return
            self.on_key(key, frame)
        log.error("카메라 프레임을 더 받을 수 없어 종료합니다.")
