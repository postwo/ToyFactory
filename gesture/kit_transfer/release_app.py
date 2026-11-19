"""놓기 판정 실시간 확인 앱. 화면에 손가락 굽힘과 판정 상태를 띄우고, 이벤트를 로그로 남긴다.

    a  KIT_READY 켜기/끄기 (셀 작업 관리 노드 대신 사람이 켠다. 시작할 때는 켜져 있음)
    q  종료

--log 를 주면 프레임마다 (시각, 굽힘, 상태, 이벤트) 를 CSV 로 남긴다. ReleaseConfig 임계값을
실제 손에 맞출 때 쓴다: 박스를 쥐었을 때와 폈을 때 굽힘이 얼마인지 보고 grip_curl, open_delta 를 정한다.
"""
import csv
import logging

from hand_gesture.apps.base import CameraApp
from hand_gesture.camera import FpsMeter
from hand_gesture.detector import HandDetector, largest_hand
from hand_gesture.visualize import GREEN, RED, WHITE, YELLOW

from .release import ReleaseState, ReleaseTracker

log = logging.getLogger("hand_gesture")

STATE_COLOR = {ReleaseState.IDLE: WHITE, ReleaseState.GRIPPING: YELLOW, ReleaseState.OPENING: GREEN}


class ReleaseLiveApp(CameraApp):
    window_title = "kit release"

    def __init__(self, config, release_config=None, log_path=None):
        super().__init__(config)
        self.tracker = ReleaseTracker(release_config)
        self.tracker.set_armed(True)
        self.log_path = log_path
        self.fps = FpsMeter()
        self.detector = None
        self._csv = None
        self.last_event = "-"

    def open_resources(self, stack):
        self.detector = stack.enter_context(HandDetector(self.config.detector))
        if self.log_path:
            f = stack.enter_context(open(self.log_path, "w", newline="", encoding="utf-8"))
            self._csv = csv.writer(f)
            self._csv.writerow(["t", "curl", "peak", "state", "event"])

    def step(self, frame):
        hands = self.detector.detect(frame.image, frame.timestamp)
        event = self.tracker.update(frame.timestamp, hands)
        self.fps.tick(frame.timestamp)
        if event is not None:
            self.last_event = str(event)
        if self._csv is not None:
            curl = self.tracker.curl
            self._csv.writerow([f"{frame.timestamp:.3f}", "" if curl is None else f"{curl:.3f}",
                                f"{self.tracker.peak:.3f}", self.tracker.state.name,
                                "" if event is None else str(event)])
        self._draw(frame.image, largest_hand(hands))

    def on_key(self, key, frame):
        if key == "a":
            self.tracker.set_armed(not self.tracker.armed)
            log.info("KIT_READY %s", "켬" if self.tracker.armed else "끔")

    def _draw(self, img, hand):
        o, t, c = self.overlay, self.tracker, self.tracker.config
        o.hand(img, hand)
        o.text(img, f"KIT_READY: {'ON' if t.armed else 'OFF'}  (a: toggle)", 0, GREEN if t.armed else RED)
        o.text(img, f"state: {t.state.name}", 1, STATE_COLOR[t.state], 0.8)
        curl = "-" if t.curl is None else f"{t.curl:.2f}"
        o.text(img, f"curl: {curl}  peak: {t.peak:.2f}  (grip>={c.grip_curl:.2f}, open by {c.open_delta:.2f})", 2)
        o.text(img, f"event: {self.last_event}", 3, YELLOW, 0.8)
        o.text(img, f"fps: {self.fps.fps:.1f}", 4, WHITE if self.fps.fps >= self.config.runtime.min_fps else RED, 0.5)
