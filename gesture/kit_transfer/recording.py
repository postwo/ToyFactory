"""2단계를 둘로 나눈 것: 영상 녹화(MediaPipe 없이) → 나중에 관절 좌표 추출.

손 검출을 돌릴 수 없는 PC(예: AVX 를 넘겨주지 않는 가상머신)에서도 촬영은 먼저 해 둘 수 있게 한다.

    녹화  RecordApp       b/e 를 누르면 delay 초 뒤 duration 초 동안 영상 저장. 화면에는 손 검출 없음
    추출  extract_pending 아직 좌표를 뽑지 않은 영상만 골라 HandDetector 로 돌리고
                          collect.py 와 똑같은 CSV(kit_hands.csv, kit_hands_sessions.csv)에 이어 씀

영상은 카메라 설정(flip 포함)이 적용된 뒤의 프레임을 그대로 저장한다. 추출할 때 다시 뒤집지 않는다.
회차 번호는 녹화할 때 정해 manifest 에 적어 두므로, 수집 앱과 섞어 써도 번호가 겹치지 않는다.
"""
import csv
import datetime
import logging
import os
from collections import Counter

import cv2

from hand_gesture.apps.base import CameraApp
from hand_gesture.config import ROOT_DIR
from hand_gesture.dataset import LandmarkDataset
from hand_gesture.visualize import RED, WHITE, YELLOW

from .collect import DATASET_CSV, KEYS, SessionLog, draw_zones, sessions_path

log = logging.getLogger("hand_gesture")

VIDEO_DIR = os.path.join(ROOT_DIR, "data", "kit_videos")
MANIFEST_COLUMNS = ["session", "label", "person", "light", "file", "frames", "fps", "time"]
LEGEND = "b: HOLDING_BOX   e: EMPTY_HAND   x: cancel   q: quit"


class Manifest:
    """녹화한 영상 목록 (data/kit_videos/manifest.csv)."""

    def __init__(self, video_dir=VIDEO_DIR):
        self.video_dir = video_dir
        self.path = os.path.join(video_dir, "manifest.csv")

    def rows(self):
        if not os.path.exists(self.path):
            return []
        with open(self.path, newline="", encoding="utf-8") as f:
            return list(csv.DictReader(f))

    def append(self, **row):
        os.makedirs(self.video_dir, exist_ok=True)
        new = not os.path.exists(self.path) or os.path.getsize(self.path) == 0
        with open(self.path, "a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, MANIFEST_COLUMNS)
            if new:
                w.writeheader()
            w.writerow(row)


def next_session(dataset_csv, manifest):
    """좌표 CSV 와 녹화 목록 양쪽에서 쓰지 않은 다음 회차 번호."""
    used = [int(r["session"]) for r in manifest.rows()]
    return max(LandmarkDataset(dataset_csv).next_session(), max(used, default=-1) + 1)


def _ts_path(video_path):
    return os.path.splitext(video_path)[0] + ".ts"


class ClipWriter:
    """영상 하나 + 프레임별 시각(.ts, 시작 기준 초). 시각은 추출 때 MediaPipe VIDEO 모드에 그대로 넘긴다."""

    def __init__(self, path, fps, size):
        self.path = path
        self._video = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"MJPG"), fps, size)
        if not self._video.isOpened():
            raise OSError(f"{path} 에 영상을 쓸 수 없습니다.")
        self._ts = open(_ts_path(path), "w")
        self._t0 = None
        self.frames = 0

    def write(self, image, timestamp):
        if self._t0 is None:
            self._t0 = timestamp
        self._video.write(image)
        self._ts.write(f"{timestamp - self._t0:.4f}\n")
        self.frames += 1

    def close(self):
        self._video.release()
        self._ts.close()

    def discard(self):
        self.close()
        for p in (self.path, _ts_path(self.path)):
            if os.path.exists(p):
                os.remove(p)


class RecordApp(CameraApp):
    window_title = "kit record"

    def __init__(self, config, person, light, duration=5.0, dataset_csv=DATASET_CSV,
                 video_dir=VIDEO_DIR, zones=None, min_seconds=1.0):
        super().__init__(config)
        self.person, self.light = person, light
        self.duration, self.delay, self.min_seconds = duration, config.collect.delay, min_seconds
        self.dataset_csv = dataset_csv
        self.manifest = Manifest(video_dir)
        self.zones = zones
        self.label = None
        self.clip = None
        self._start_at = 0.0
        self._last_ts = 0.0
        self.counts = Counter(r["label"] for r in self.manifest.rows())

    # 상태: 대기(label None) → 카운트다운(label 있음, clip None) → 녹화(clip 있음)
    def step(self, frame):
        now = self._last_ts = frame.timestamp
        if self.label is not None and self.clip is None and now >= self._start_at:
            self._open_clip(frame)
        if self.clip is not None:
            self.clip.write(frame.image, now)   # 화면 표시를 그리기 전에 깨끗한 프레임 저장
            if now - self._start_at >= self.duration:
                self._finish()
        self._draw(frame)

    def on_key(self, key, frame):
        if key == "x" and self.label is not None:
            self._cancel("취소")
            return
        label = KEYS.get(key)
        if label is None:
            return
        if self.label is not None:
            log.info("%s 녹화 중입니다. 끝난 뒤 다시 누르세요 (x: 취소).", self.label)
            return
        self.label, self._start_at = label.value, frame.timestamp + self.delay

    def on_stop(self, camera):
        if self.clip is not None:
            if self._last_ts - self._start_at >= self.min_seconds:
                self._finish(partial=True)
            else:
                self._cancel("너무 짧아 버림")
        if camera.reconnects:
            log.info("녹화 중 카메라 재연결 %d번", camera.reconnects)

    def _open_clip(self, frame):
        self.session = next_session(self.dataset_csv, self.manifest)
        os.makedirs(self.manifest.video_dir, exist_ok=True)
        name = f"s{self.session:04d}_{self.label}_{self.person}_{self.light}.avi"
        h, w = frame.image.shape[:2]
        self.clip = ClipWriter(os.path.join(self.manifest.video_dir, name), self.config.camera.fps, (w, h))

    def _finish(self, partial=False):
        clip, label = self.clip, self.label
        clip.close()
        self.manifest.append(session=self.session, label=label, person=self.person, light=self.light,
                             file=os.path.basename(clip.path), frames=clip.frames,
                             fps=self.config.camera.fps,
                             time=datetime.datetime.now().isoformat(timespec="seconds"))
        self.counts[label] += 1
        note = " (중간에 끝남)" if partial else ""
        log.info("session %d: %s 영상 %d프레임 저장%s → %s", self.session, label, clip.frames, note,
                 os.path.basename(clip.path))
        self.clip, self.label = None, None

    def _cancel(self, why):
        if self.clip is not None:
            self.clip.discard()
        log.info("%s 녹화 %s", self.label, why)
        self.clip, self.label = None, None

    def _draw(self, frame):
        img, o = frame.image, self.overlay
        draw_zones(img, self.zones)
        now = frame.timestamp
        if self.clip is not None:
            o.text(img, f"[{self.label}] REC {now - self._start_at:.1f}/{self.duration:.0f}s  (x: cancel)", 0, RED, 0.8)
        elif self.label is not None:
            o.text(img, f"[{self.label}] ready... {max(0.0, self._start_at - now):.1f}s", 0, YELLOW, 0.8)
        else:
            o.text(img, LEGEND, 0, scale=0.5)
        o.text(img, f"person={self.person} light={self.light}  (no hand detection while recording)", 1, scale=0.5)
        for i, label in enumerate(KEYS.values()):
            o.text(img, f"{label.value:<12} {self.counts[label.value]:>2} clips", 2 + i, WHITE, 0.5)



def read_clip(video_path, fps):
    """(이미지, 시작 기준 초) 를 차례로 낸다. .ts 가 없거나 모자라면 fps 로 시각을 만든다."""
    times = []
    if os.path.exists(_ts_path(video_path)):
        with open(_ts_path(video_path)) as f:
            times = [float(line) for line in f if line.strip()]
    cap = cv2.VideoCapture(video_path)
    i = 0
    try:
        while True:
            ok, image = cap.read()
            if not ok:
                return
            yield image, times[i] if i < len(times) else i / fps
            i += 1
    finally:
        cap.release()


def extract_pending(make_detector, dataset_csv=DATASET_CSV, video_dir=VIDEO_DIR, max_frames=None,
                    min_hand_ratio=0.5):
    """좌표를 아직 뽑지 않은 영상을 처리해 CSV 에 이어 쓴다. 처리한 회차 요약 목록을 돌려준다.

    make_detector: 영상마다 새 HandDetector 를 만드는 함수. VIDEO 모드는 앞 프레임을 따라가므로
                   영상끼리 추적이 이어지지 않게 하나씩 새로 만든다. 테스트에서는 가짜 검출기를 넘긴다.
    max_frames:    회차마다 저장할 손 프레임 최대 수 (None 이면 손이 보인 프레임 전부).
    """
    from hand_gesture.detector import largest_hand

    session_log = SessionLog(sessions_path(dataset_csv))
    done = {r["session"] for r in session_log.rows()}
    pending = [r for r in Manifest(video_dir).rows() if r["session"] not in done]
    results = []
    if not pending:
        return results
    with LandmarkDataset(dataset_csv).writer() as writer:
        for row in pending:
            path = os.path.join(video_dir, row["file"])
            if not os.path.exists(path):
                log.warning("session %s: %s 가 없어 건너뜁니다.", row["session"], row["file"])
                continue
            total = saved = 0
            hands = Counter()
            with make_detector() as detector:
                for image, t in read_clip(path, float(row["fps"])):
                    total += 1
                    hand = largest_hand(detector.detect(image, t))
                    if hand is None or (max_frames is not None and saved >= max_frames):
                        continue
                    writer.write(int(row["session"]), row["label"], hand)
                    hands[hand.handedness] += 1
                    saved += 1
            writer.flush()
            main_hand = hands.most_common(1)[0][0] if hands else "-"
            session_log.append(session=row["session"], label=row["label"], saved=saved, person=row["person"],
                               light=row["light"], hand=main_hand, time=row["time"])
            ratio = saved / total if total else 0.0
            if ratio < min_hand_ratio and max_frames is None:
                log.warning("session %s: 손이 보인 프레임이 %d/%d (%.0f%%) 뿐입니다. 다시 찍는 것을 고려하세요.",
                            row["session"], saved, total, ratio * 100)
            log.info("session %s: %s %d/%d프레임 저장 (%s손) ← %s", row["session"], row["label"], saved, total,
                     main_hand, row["file"])
            results.append((row["session"], row["label"], saved, total, main_hand))
    return results
