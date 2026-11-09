"""3단계: 실시간 확인.

raw       프레임 하나의 분류 결과 (확률이 기준 미만이거나 손이 없으면 NONE)
confirmed 최근 window프레임 중 min_votes프레임 이상 같을 때 바뀜. 그 전에는 이전 값 유지
action    confirmed가 바뀌는 순간에만 한 번 나오는 명령 (나중에 /hand_action으로 발행)
"""
import logging

from ..camera import FpsMeter
from ..labels import Direction, Gesture
from ..pipeline import GestureRecognizer
from ..visualize import GREEN, RED, WHITE, YELLOW
from .base import CameraApp

log = logging.getLogger("hand_gesture")


class RealtimeApp(CameraApp):
    window_title = "realtime"

    def __init__(self, config):
        super().__init__(config)
        self.fps = FpsMeter()
        self.last_command, self.last_latency = "-", None
        self.recognizer = self.result = None

    def open_resources(self, stack):
        self.recognizer = stack.enter_context(GestureRecognizer.from_config(self.config))   # 모델 문제면 카메라를 열기 전에 끝냄
        if (warning := self.recognizer.classifier.version_warning) is not None:
            log.warning(warning)

    def step(self, frame):
        self.result = self.recognizer.process(frame.image, frame.timestamp)
        self.fps.tick(frame.timestamp)
        if self.result.command is not None:
            self._log(self.result)
        self._draw(frame.image, self.result)

    def _log(self, result):
        self.last_command = str(result.command)
        if result.latency is not None:
            self.last_latency = result.latency
        lat = f"  (손을 든 뒤 {result.latency:.2f}s)" if result.latency is not None else ""
        log.info("%-10s -> %-7s conf=%.2f%s", result.confirmed.value, self.last_command, result.confidence, lat)

    def _draw(self, img, r):
        o = self.overlay
        o.hand(img, r.hand)
        if r.error is not None:
            raw = f"ERROR ({type(r.error).__name__})"
        elif r.hand is None:
            raw = "NONE (no hand)"
        elif r.raw is Gesture.NONE:
            raw = f"NONE ({r.prediction.candidate.value} {r.prediction.probability:.2f})"
        else:
            raw = f"{r.raw.value} {r.prediction.probability:.2f}"
        o.text(img, f"raw: {raw}", 0, RED if r.error else WHITE)
        o.text(img, f"confirmed: {r.confirmed.value} ({r.confidence:.2f})", 1, YELLOW, 0.8)
        o.text(img, f"action: {self.last_command}", 2, GREEN, 0.8)
        if self.last_latency is not None:
            o.text(img, f"latency: {self.last_latency:.2f}s", 3, scale=0.5)
        o.text(img, f"fps: {self.fps.fps:.1f}", 4, WHITE if self.fps.fps >= self.config.runtime.min_fps else RED, 0.5)
        o.text(img, f"hand: {r.hand.handedness if r.hand else '-'}", 5, scale=0.5)
        if r.direction is not Direction.NONE:
            o.text(img, f"direction: {r.direction.name}", 6, GREEN, 0.8)
