"""1단계: 데이터 수집.

키를 누르면 delay초 뒤 손이 보이는 프레임 count개를 CSV에 저장함.
키를 한 번 누를 때마다 수집 회차(session) 번호가 하나씩 늘어남.
"""
import logging

from ..collection import CollectState, SampleCollector
from ..dataset import LandmarkDataset
from ..detector import HandDetector, largest_hand
from ..labels import Gesture
from ..visualize import GREEN, RED, WHITE, YELLOW
from .base import CameraApp

log = logging.getLogger("hand_gesture")


class CollectApp(CameraApp):
    window_title = "collect"

    def __init__(self, config):
        super().__init__(config)
        self.dataset = LandmarkDataset(config.paths.dataset_csv)
        self.stats = self.dataset.load().stats() if self.dataset.exists else {}
        self.count = config.collect.count
        self.detector = self.collector = None
        self.hand = None
        self._camera_reconnects = lambda: 0

    def open_resources(self, stack):
        print("키:", Gesture.key_legend())
        writer = stack.enter_context(self.dataset.writer())
        self.detector = stack.enter_context(HandDetector(self.config.detector))
        self.collector = SampleCollector(writer, self.dataset.next_session(), self.config.collect)

    def step(self, frame):
        self.hand = largest_hand(self.detector.detect(frame.image, frame.timestamp))
        if (result := self.collector.update(self.hand, frame.timestamp)) is not None:
            self._record(result)
        self._draw(frame, self.hand)

    def on_key(self, key, frame):
        gesture = Gesture.from_key(key)
        if gesture is not None and not self.collector.start(gesture.value, frame.timestamp):
            log.info("%s 수집 중입니다. 끝난 뒤 다시 누르세요.", self.collector.label)

    def on_stop(self, camera):
        # 녹화 중이던 회차는 저장하고 알려 줌
        if (result := self.collector.stop()) is not None:
            self._record(result, partial=True)
        if camera.reconnects:
            log.info("수집 중 카메라 재연결 %d번", camera.reconnects)

    def _record(self, result, partial=False):
        frames, sessions = self.stats.get(result.label, (0, 0))
        self.stats[result.label] = (frames + result.saved, sessions + 1)
        note = f" (중간에 끝나 {result.saved}/{self.count}개만)" if partial else ""
        log.info("session %d: %s %d개 저장%s, 누적 %d개", result.session, result.label, result.saved, note,
                 frames + result.saved)

    def _draw(self, frame, hand):
        img, o, collector = frame.image, self.overlay, self.collector
        o.hand(img, hand)
        if collector.state is CollectState.COUNTDOWN:
            o.text(img, f"[{collector.label}] ready... {collector.remaining(frame.timestamp):.1f}s", 0, YELLOW, 0.8)
        elif collector.state is CollectState.RECORDING:
            o.text(img, f"[{collector.label}] REC {collector.saved}/{collector.count}", 0, RED, 0.8)
        else:
            o.text(img, Gesture.key_legend(), 0, scale=0.5)
        enough = self.config.collect.min_sessions
        for i, g in enumerate(Gesture.trainable()):
            frames, sessions = self.stats.get(g.value, (0, 0))
            o.text(img, f"{g.value:<11} {frames:>4} ({sessions} sessions)", 2 + i, GREEN if sessions >= enough else WHITE, 0.5)
        o.text(img, f"hand: {hand.handedness if hand else '-'}", 2 + len(Gesture.trainable()), scale=0.5)
