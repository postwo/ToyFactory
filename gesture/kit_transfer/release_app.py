"""놓기 판정 실시간 확인 앱. 화면에 손가락 굽힘과 판정 상태를 띄우고, 이벤트를 로그로 남긴다.

    a  KIT_READY 켜기/끄기 (셀 작업 관리 노드 대신 사람이 켠다. 시작할 때는 켜져 있음)
    q  종료

--log 를 주면 프레임마다 (시각, 굽힘, 상태, 이벤트, 손 중심·크기, 화면의 판정:
손이 있으면 지금 나가면 나올 판정, 없으면 마지막으로 확정된 판정) 를 CSV 로 남긴다.
놓을 때와 가져갈 때 LIMO 위 굽힘과 앞뒤 굽힘이 얼마나 다른지 보고 change_delta 를 정한다. 로그는 ReleaseTracker.update_curl 로
다시 돌려 볼 수 있다 (굽힘 칸은 이미 거른 값이므로 smoothing=1.0 으로).
"""
import csv
import logging

from hand_gesture.apps.base import CameraApp
from hand_gesture.camera import FpsMeter
from hand_gesture.detector import HandDetector, largest_hand
from hand_gesture.visualize import GREEN, RED, WHITE, YELLOW

from .release import ReleaseState, ReleaseTracker, Verdict

log = logging.getLogger("hand_gesture")

STATE_COLOR = {ReleaseState.IDLE: WHITE, ReleaseState.WATCHING: YELLOW, ReleaseState.EXPIRED: RED}
GUESS_COLOR = {Verdict.PASSED: WHITE, Verdict.PLACED: GREEN, Verdict.TAKEN: YELLOW}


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
            self._csv.writerow(["t", "curl", "state", "event", "cx", "cy", "area", "guess"])

    def step(self, frame):
        hands = self.detector.detect(frame.image, frame.timestamp)
        event = self.tracker.update(frame.timestamp, hands)
        self.fps.tick(frame.timestamp)
        if event is not None:
            self.last_event = str(event)
        if self._csv is not None:
            curl = self.tracker.curl
            hand = largest_hand(hands)
            pos = ["", "", ""] if hand is None else [f"{hand.center[0]:.3f}", f"{hand.center[1]:.3f}",
                                                     f"{hand.bbox_area:.4f}"]
            self._csv.writerow([f"{frame.timestamp:.3f}", "" if curl is None else f"{curl:.3f}",
                                self.tracker.state.name,
                                "" if event is None else str(event), *pos,
                                self._shown()[1].name])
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
        label, verdict, info = self._shown()
        fmt = lambda k: "-" if info.get(k) is None else f"{info[k]:.2f}"
        o.text(img, f"curl: {curl}  in {fmt('approach')} / on {fmt('base')} / out {fmt('leave_min')}~{fmt('leave_max')}"
                    f"  (change {c.change_delta:.2f})", 2)
        o.text(img, f"{label}: {verdict.name}", 5, GUESS_COLOR[verdict], 0.8)
        o.text(img, f"event: {self.last_event}", 3, YELLOW, 0.8)
        o.text(img, f"fps: {self.fps.fps:.1f}", 4, WHITE if self.fps.fps >= self.config.runtime.min_fps else RED, 0.5)

    def _shown(self):
        """손이 있으면 지금 나가면 나올 판정, 없으면 마지막으로 확정된 판정 (다음 손이 올 때까지 남김)."""
        t = self.tracker
        if t.state is ReleaseState.IDLE and t.last is not None:
            return "result", *t.last
        return "guess", *t.guess()
