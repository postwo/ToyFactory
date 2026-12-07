"""2단계: 박스 든 손 / 빈손 데이터 수집.

hand_gesture 의 수집 뼈대(CameraApp, SampleCollector, DatasetWriter)를 그대로 쓰고
라벨만 두 가지로 바꾼다. 구판 7개 라벨 코드(hand_gesture/labels.py)는 건드리지 않는다.

저장 형식은 hand_gesture 와 같은 원본 좌표 CSV 라서, 나중에 특징값을 바꿔도 다시 모을 필요가 없다.
회차마다 수집 조건(사람·조명)을 따로 sessions CSV 에 남겨, 계획안의 수집 조건을 채웠는지 확인한다.

    b  박스 든 손 (HOLDING_BOX)   키트박스를 실제로 쥔 손
    e  빈손       (EMPTY_HAND)    박스 없이 쥐는 시늉, 편 손, 반쯤 쥔 손 등 여러 모양
    q  종료
"""
import csv
import datetime
import logging
import os
from collections import defaultdict
from enum import Enum

import cv2
import pandas as pd

from hand_gesture.apps.base import CameraApp
from hand_gesture.collection import CollectState, SampleCollector
from hand_gesture.config import ROOT_DIR
from hand_gesture.dataset import LandmarkDataset
from hand_gesture.detector import HandDetector, largest_hand
from hand_gesture.visualize import GREEN, RED, WHITE, YELLOW

from .zones import Zones

log = logging.getLogger("hand_gesture")

DATASET_CSV = os.path.join(ROOT_DIR, "data", "kit_hands.csv")
CYAN = (255, 255, 0)


class KitHandLabel(str, Enum):
    HOLDING_BOX = "HOLDING_BOX"
    EMPTY_HAND = "EMPTY_HAND"


KEYS = {"b": KitHandLabel.HOLDING_BOX, "e": KitHandLabel.EMPTY_HAND}
LEGEND = "b: HOLDING_BOX   e: EMPTY_HAND   q: quit"
SESSION_COLUMNS = ["session", "label", "saved", "person", "light", "hand", "time"]


def sessions_path(dataset_csv):
    root, _ = os.path.splitext(dataset_csv)
    return root + "_sessions.csv"


class SessionLog:
    """회차별 수집 조건 기록. 학습에는 쓰지 않고 조건 확인용."""

    def __init__(self, path):
        self.path = path

    def rows(self):
        if not os.path.exists(self.path):
            return []
        with open(self.path, newline="", encoding="utf-8") as f:
            return list(csv.DictReader(f))

    def append(self, **row):
        new = not os.path.exists(self.path) or os.path.getsize(self.path) == 0
        with open(self.path, "a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, SESSION_COLUMNS)
            if new:
                w.writeheader()
            w.writerow(row)


def draw_zones(img, zones):
    """zones.yaml 구역을 하늘색 사각형으로 그림. 작업대 테이프와 맞는지 보는 용도."""
    if zones is None:
        return
    h, w = img.shape[:2]
    for name in zones.names:
        z = zones[name]
        p0, p1 = (int(z.x0 * w), int(z.y0 * h)), (int(z.x1 * w), int(z.y1 * h))
        cv2.rectangle(img, p0, p1, CYAN, 2)
        cv2.putText(img, name, (p0[0] + 4, p1[1] - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.5, CYAN, 1)


def coverage(rows):
    """{라벨: (회차 수, 사람 집합, 조명 집합, 손 집합)}"""
    out = defaultdict(lambda: [0, set(), set(), set()])
    for r in rows:
        c = out[r["label"]]
        c[0] += 1
        c[1].add(r["person"])
        c[2].add(r["light"])
        c[3].add(r["hand"])
    return out


class KitCollectApp(CameraApp):
    window_title = "kit collect"

    def __init__(self, config, person, light, dataset_csv=DATASET_CSV, zones=None):
        super().__init__(config)
        self.person, self.light = person, light
        self.dataset = LandmarkDataset(dataset_csv)
        self.session_log = SessionLog(sessions_path(dataset_csv))
        self.frames = self._frame_counts()
        self.zones = zones
        self.detector = self.collector = self.hand = None
        self._hands_seen = defaultdict(int)   # 녹화 중 본 손(Left/Right) 수. 회차의 주 사용 손 기록용

    def _frame_counts(self):
        if not self.dataset.exists:
            return defaultdict(int)
        df = pd.read_csv(self.dataset.path, usecols=["label"], on_bad_lines="skip")
        return defaultdict(int, df["label"].value_counts().to_dict())

    def open_resources(self, stack):
        print("키:", LEGEND)
        writer = stack.enter_context(self.dataset.writer())
        self.detector = stack.enter_context(HandDetector(self.config.detector))
        self.collector = SampleCollector(writer, self.dataset.next_session(), self.config.collect)

    def step(self, frame):
        self.hand = largest_hand(self.detector.detect(frame.image, frame.timestamp))
        if self.collector.state is CollectState.RECORDING and self.hand is not None:
            self._hands_seen[self.hand.handedness] += 1
        if (result := self.collector.update(self.hand, frame.timestamp)) is not None:
            self._record(result)
        self._draw(frame)

    def on_key(self, key, frame):
        label = KEYS.get(key)
        if label is None:
            return
        if self.collector.start(label.value, frame.timestamp):
            self._hands_seen.clear()
        else:
            log.info("%s 수집 중입니다. 끝난 뒤 다시 누르세요.", self.collector.label)

    def on_stop(self, camera):
        if (result := self.collector.stop()) is not None:
            self._record(result, partial=True)
        if camera.reconnects:
            log.info("수집 중 카메라 재연결 %d번", camera.reconnects)

    def _record(self, result, partial=False):
        hand = max(self._hands_seen, key=self._hands_seen.get, default="-")
        self.session_log.append(session=result.session, label=result.label, saved=result.saved,
                                person=self.person, light=self.light, hand=hand,
                                time=datetime.datetime.now().isoformat(timespec="seconds"))
        self.frames[result.label] += result.saved
        note = f" (중간에 끝나 {result.saved}/{self.collector.count}개만)" if partial else ""
        log.info("session %d: %s %d개 저장%s (%s, %s, %s손), 누적 %d개", result.session, result.label,
                 result.saved, note, self.person, self.light, hand, self.frames[result.label])

    def _draw(self, frame):
        img, o, c = frame.image, self.overlay, self.collector
        draw_zones(img, self.zones)
        o.hand(img, self.hand)
        if c.state is CollectState.COUNTDOWN:
            o.text(img, f"[{c.label}] ready... {c.remaining(frame.timestamp):.1f}s", 0, YELLOW, 0.8)
        elif c.state is CollectState.RECORDING:
            o.text(img, f"[{c.label}] REC {c.saved}/{c.count}", 0, RED, 0.8)
        else:
            o.text(img, LEGEND, 0, scale=0.5)
        o.text(img, f"person={self.person} light={self.light}", 1, scale=0.5)
        cov = coverage(self.session_log.rows())
        enough = self.config.collect.min_sessions
        for i, label in enumerate(KitHandLabel):
            n, people, lights, hands = cov.get(label.value, (0, set(), set(), set()))
            ok = n >= enough and len(people) >= 2 and len(lights) >= 2 and {"Left", "Right"} <= hands
            text = (f"{label.value:<12} {self.frames[label.value]:>5}f {n:>2}s "
                    f"ppl{len(people)} light{len(lights)} {'/'.join(sorted(hands)) or '-'}")
            o.text(img, text, 2 + i, GREEN if ok else WHITE, 0.5)
        o.text(img, f"hand: {self.hand.handedness if self.hand else '-'}", 4, scale=0.5)
