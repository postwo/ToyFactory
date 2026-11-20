"""놓기 판정 실시간 확인 앱. 화면에 손가락 굽힘과 판정 상태를 띄우고, 이벤트를 로그로 남긴다.

    a  KIT_READY 켜기/끄기 (셀 작업 관리 노드 대신 사람이 켠다. 시작할 때는 켜져 있음)
    r  적재함 기준 사진 다시 찍기 (손을 화면에서 뺀 뒤 누른다)
    q  종료

박스 유무(BoxPresence.limo_deck)를 함께 쓰면 '놓았다' 판정에 거부권이 걸린다. 적재함에 박스가
안 보이면 HANDED_OVER 대신 CANCELLED(NO_OBJECT) 가 난다. 기준 사진은 **빈 적재함**이어야 하므로
KIT_READY 를 켠 뒤 손이 화면에서 빠진 첫 프레임에 자동으로 찍고, 틀렸으면 r 로 다시 찍는다.

--log 를 주면 프레임마다 (시각, 굽힘, 상태, 이벤트, 손 중심·크기, 화면의 판정: 손이 있으면 지금
나가면 나올 판정, 없으면 마지막으로 확정된 판정, 박스 유무, 기준 사진과의 변화 비율) 를 CSV 로 남긴다.
놓을 때와 가져갈 때 LIMO 위 굽힘과 앞뒤 굽힘이 얼마나 다른지 보고 change_delta 를, 변화 비율을 보고
box_presence 의 change_ratio 를 정한다. 로그는 ReleaseTracker.update_curl 로 다시 돌려 볼 수 있다
(굽힘 칸은 이미 거른 값이므로 smoothing=1.0 으로). **칸을 빼지 말 것** — 구판 로그 하나가 손 높이
칸이 없어 다시 돌리지 못했다. 칸은 뒤에 붙이기만 한다.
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
BOX_TEXT = {True: ("box: 있음", GREEN), False: ("box: 없음 (놓기 거부)", RED),
            None: ("box: 안 봄", WHITE)}


class ReleaseLiveApp(CameraApp):
    window_title = "kit release"

    def __init__(self, config, release_config=None, log_path=None, presence=None):
        """presence: BoxPresence.limo_deck() 또는 None (None 이면 손 움직임만으로 판정)."""
        super().__init__(config)
        self.tracker = ReleaseTracker(release_config)
        self.tracker.set_armed(True)
        self.presence = presence
        self.log_path = log_path
        self.fps = FpsMeter()
        self.detector = None
        self._csv = None
        self._need_reference = presence is not None
        self.last_event = "-"

    def open_resources(self, stack):
        self.detector = stack.enter_context(HandDetector(self.config.detector))
        if self.log_path:
            f = stack.enter_context(open(self.log_path, "w", newline="", encoding="utf-8"))
            self._csv = csv.writer(f)
            self._csv.writerow(["t", "curl", "state", "event", "cx", "cy", "area", "guess",
                                "box", "box_change"])

    def step(self, frame):
        hands = self.detector.detect(frame.image, frame.timestamp)
        hand = largest_hand(hands)
        scene = self._look_at_box(frame.image, hand)
        event = self.tracker.update(frame.timestamp, hands, scene)
        self.fps.tick(frame.timestamp)
        if event is not None:
            self.last_event = str(event)
        if self._csv is not None:
            self._write_row(frame.timestamp, hand, event)
        self._draw(frame.image, hand)

    def _look_at_box(self, image, hand):
        """적재함을 보고 SceneObservation 을 만든다. 박스 유무를 안 쓰면 None.

        기준 사진은 빈 적재함이어야 하므로 손이 보이는 동안은 찍지 않는다.
        손이 구역을 가리는 동안은 BoxPresence 가 직전 판단을 유지한다.
        """
        if self.presence is None:
            return None
        if self._need_reference:
            if hand is not None:
                return self.presence.scene()    # 기준 전: 막는 쪽(박스 없음)으로 나온다
            self.presence.arm(image)
            self._need_reference = False
            log.info("적재함 기준 사진 찍음 (지금 모습을 '빈 적재함'으로 봄)")
        self.presence.update(image, hand_in_zone=hand is not None)
        return self.presence.scene()

    def _write_row(self, t, hand, event):
        curl = self.tracker.curl
        pos = ["", "", ""] if hand is None else [f"{hand.center[0]:.3f}", f"{hand.center[1]:.3f}",
                                                 f"{hand.bbox_area:.4f}"]
        box = self.tracker.box_on_deck
        ratio = "" if self.presence is None else f"{self.presence.change_ratio:.3f}"
        self._csv.writerow([f"{t:.3f}", "" if curl is None else f"{curl:.3f}",
                            self.tracker.state.name,
                            "" if event is None else str(event), *pos,
                            self._shown()[1].name,
                            "" if box is None else int(box), ratio])

    def on_key(self, key, frame):
        if key == "a":
            self.tracker.set_armed(not self.tracker.armed)
            log.info("KIT_READY %s", "켬" if self.tracker.armed else "끔")
            if self.tracker.armed:
                self._rearm_box()
        elif key == "r":
            self._rearm_box()

    def _rearm_box(self):
        """적재함 기준 사진을 다시 찍게 한다 (다음에 손이 안 보이는 프레임에서)."""
        if self.presence is None:
            return
        self.presence.disarm()
        self._need_reference = True
        log.info("적재함 기준 사진을 다시 찍습니다 (손을 화면에서 빼 주세요)")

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
        o.text(img, self._box_text(), 6, BOX_TEXT[t.box_on_deck][1], 0.8)

    def _box_text(self):
        if self.presence is None:
            return BOX_TEXT[None][0]
        if self._need_reference:
            return "box: 기준 사진 대기 (손을 화면에서 빼세요)"
        return f"{BOX_TEXT[self.tracker.box_on_deck][0]}  (변화 {self.presence.change_ratio:.2f}" \
               f" / {self.presence.config.change_ratio:.2f}, r: 기준 다시)"

    def _shown(self):
        """손이 있으면 지금 나가면 나올 판정, 없으면 마지막으로 확정된 판정 (다음 손이 올 때까지 남김)."""
        t = self.tracker
        if t.state is ReleaseState.IDLE and t.last is not None:
            return "result", *t.last
        return "guess", *t.guess()
