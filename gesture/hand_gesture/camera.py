"""웹캠 입력.

예외 처리 (계획안 9장):
- 시작할 때 열기 실패: open_retries번 재시도 후 CameraError
- 사용 중 프레임 읽기 실패(USB 빠짐 등): reconnect_interval초마다 다시 연결. 그동안은 프레임을
  내보내지 않으므로, ROS 노드라면 발행이 끊겨 상태 머신의 2초 규칙으로 LIMO가 정지함
"""
import logging
import sys
import threading
import time
from dataclasses import dataclass

import cv2
import numpy as np

from .config import CameraConfig
from .errors import CameraError

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Frame:
    image: np.ndarray   # BGR
    timestamp: float    # time.monotonic() 기준 초


def crop_image(image, box):
    """box (x0, y0, x1, y1, 화면 비율) 부분만 잘라 새 배열로. 1픽셀보다 작아지지 않게 함."""
    h, w = image.shape[:2]
    x0, y0, x1, y1 = box
    c0, r0 = int(x0 * w), int(y0 * h)
    c1, r1 = max(int(x1 * w), c0 + 1), max(int(y1 * h), r0 + 1)
    return np.ascontiguousarray(image[r0:r1, c0:c1])


class Camera:
    """OpenCV 카메라. FOURCC → 해상도 → fps 순서로 지정 (OpenCV가 열면서 포맷을 덮어쓰기 때문)."""

    def __init__(self, config=None):
        self.config = config or CameraConfig()
        self._cap = None
        self._closed = True
        self.reconnects = 0

    # ---- 열기 / 닫기 ----
    def _open_device(self):
        c = self.config
        backend = cv2.CAP_V4L2 if sys.platform.startswith("linux") else cv2.CAP_ANY
        cap = cv2.VideoCapture(c.device, backend)
        if not cap.isOpened():
            cap.release()
            return False
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*c.fourcc))
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, c.width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, c.height)
        cap.set(cv2.CAP_PROP_FPS, c.fps)
        self._cap = cap
        return True

    def _release_device(self):
        if self._cap is not None:
            self._cap.release()
            self._cap = None

    def open(self):
        c = self.config
        for attempt in range(1, c.open_retries + 1):
            if self._open_device():
                self._closed = False
                w, h, f = self.actual_settings
                if (w, h) != (c.width, c.height):
                    log.warning("요청한 해상도 %dx%d 대신 %dx%d로 열렸습니다.", c.width, c.height, w, h)
                return self
            log.warning("카메라 %s 열기 실패 (%d/%d)", c.device, attempt, c.open_retries)
            if attempt < c.open_retries:
                time.sleep(c.reconnect_interval)
        raise CameraError(f"카메라 {c.device}를 열 수 없습니다. 연결 상태나 --camera 값을 확인하세요.")

    def close(self):
        self._closed = True
        self._release_device()

    @property
    def closed(self):
        return self._closed

    @property
    def actual_settings(self):
        """카메라가 실제로 받아들인 (가로, 세로, fps). 요청값과 다를 수 있음."""
        if self._cap is None:
            return 0, 0, 0.0
        return (int(self._cap.get(cv2.CAP_PROP_FRAME_WIDTH)),
                int(self._cap.get(cv2.CAP_PROP_FRAME_HEIGHT)),
                self._cap.get(cv2.CAP_PROP_FPS))

    # ---- 읽기 ----
    def _grab(self):
        if self._cap is None:
            return None
        try:
            ok, image = self._cap.read()
        except cv2.error as e:
            log.warning("프레임 읽기 오류: %s", e)
            return None
        if not ok or image is None or image.size == 0:
            return None
        if self.config.flip:
            image = cv2.flip(image, 1)
        if self.config.crop is not None:
            image = crop_image(image, self.config.crop)
        return Frame(image, time.monotonic())

    def _reconnect(self):
        """연결될 때까지 재시도. 성공하면 True, 닫혔거나 횟수를 넘으면 False."""
        c = self.config
        self._release_device()
        attempt = 0
        while not self._closed:
            attempt += 1
            if c.max_reconnects is not None and attempt > c.max_reconnects:
                log.error("카메라 재연결 %d번 실패, 중단합니다.", c.max_reconnects)
                return False
            log.warning("카메라 연결 끊김, %.1f초 뒤 재연결 시도 (%d번째)", c.reconnect_interval, attempt)
            time.sleep(c.reconnect_interval)
            if self._open_device():
                self.reconnects += 1
                log.info("카메라 재연결 성공")
                return True
        return False

    def read(self):
        """다음 프레임. 끊기면 다시 연결될 때까지 기다림. 닫혔거나 재연결을 포기하면 None."""
        while not self._closed:
            frame = self._grab()
            if frame is not None:
                return frame
            if not self._reconnect():
                return None
        return None

    # ---- 편의 ----
    def __enter__(self):
        return self.open()

    def __exit__(self, *exc):
        self.close()

    def __iter__(self):
        while (frame := self.read()) is not None:
            yield frame


class ThreadedCamera(Camera):
    """별도 스레드가 계속 읽고, read()는 아직 처리하지 않은 가장 최신 프레임을 돌려줌.

    처리(인식)가 카메라보다 느리면 일반 Camera는 버퍼에 쌓인 옛 프레임을 읽어 지연이 커지는데,
    이 클래스는 중간 프레임을 버리므로 지연이 한 프레임 이내로 유지됨. 재연결도 이 스레드가 함.
    """

    def __init__(self, config=None):
        super().__init__(config)
        self._cond = threading.Condition()
        self._latest = None
        self._seq = 0
        self._read_seq = 0
        self._stopped = False
        self._thread = None

    def open(self):
        super().open()
        self._stopped = False
        self._thread = threading.Thread(target=self._loop, name="camera", daemon=True)
        self._thread.start()
        return self

    def _loop(self):
        try:
            while True:
                frame = Camera.read(self)  # 끊기면 여기서 재연결
                with self._cond:
                    if frame is None:
                        self._stopped = True
                        self._cond.notify_all()
                        return
                    self._latest = frame
                    self._seq += 1
                    self._cond.notify_all()
        except Exception:  # 스레드에서 난 예외는 밖으로 안 나오므로 기록하고 멈춤
            log.exception("카메라 스레드 오류")
            with self._cond:
                self._stopped = True
                self._cond.notify_all()

    def read(self):
        with self._cond:
            self._cond.wait_for(lambda: self._seq > self._read_seq or self._stopped)
            if self._seq > self._read_seq:
                self._read_seq = self._seq
                return self._latest
            return None

    def close(self):
        self._closed = True
        if self._thread is not None:
            self._thread.join(timeout=self.config.reconnect_interval + 1.0)
            self._thread = None
        with self._cond:
            self._stopped = True
            self._cond.notify_all()
        self._release_device()


def create_camera(config=None):
    config = config or CameraConfig()
    return ThreadedCamera(config) if config.threaded else Camera(config)


class FpsMeter:
    """지수 이동 평균으로 fps 계산."""

    def __init__(self, smoothing=0.1):
        self.smoothing = smoothing
        self.fps = 0.0
        self._last = None

    def tick(self, now=None):
        now = time.monotonic() if now is None else now
        if self._last is not None and now > self._last:
            inst = 1.0 / (now - self._last)
            self.fps = inst if self.fps == 0 else (1 - self.smoothing) * self.fps + self.smoothing * inst
        self._last = now
        return self.fps
