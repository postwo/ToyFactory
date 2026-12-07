"""수집 데이터 CSV 읽기·쓰기.

특징값이 아니라 원본 좌표(화면 좌표 + world 좌표)를 저장하므로, 특징값 계산 방식을 바꿔도
다시 수집할 필요가 없음. session은 키를 한 번 누른 수집 회차 번호로, 학습/시험을 이 단위로 나눔.

예외 처리:
- 수집 중 강제 종료로 마지막 줄이 잘렸거나, 값이 NaN/무한대인 줄은 건너뛰고 몇 줄인지 알려 줌
- 모르는 라벨(오타, 예전 라벨)은 건너뜀
- 열 구성이 다른 예전 형식 파일에는 이어 쓰지 않고 DatasetError
"""
import csv
import logging
import os
from dataclasses import dataclass

import numpy as np
import pandas as pd

from .errors import DatasetError
from .labels import Gesture, label_values

log = logging.getLogger(__name__)

IMAGE_COLUMNS = [f"{a}{i}" for i in range(21) for a in ("x", "y", "z")]
WORLD_COLUMNS = [f"w{a}{i}" for i in range(21) for a in ("x", "y", "z")]
COLUMNS = ["session", "label", "handedness", "score"] + IMAGE_COLUMNS + WORLD_COLUMNS
_KNOWN_LABELS = {g.value for g in Gesture.trainable()}


@dataclass
class Samples:
    landmarks: np.ndarray   # (N, 21, 3)
    world: np.ndarray       # (N, 21, 3)
    handedness: np.ndarray  # (N,)
    labels: np.ndarray      # (N,) 문자열
    sessions: np.ndarray    # (N,)

    def __len__(self):
        return len(self.labels)

    def subset(self, idx):
        return Samples(self.landmarks[idx], self.world[idx], self.handedness[idx],
                       self.labels[idx], self.sessions[idx])

    def stats(self):
        """{라벨: (프레임 수, 회차 수)}"""
        out = {}
        for label in np.unique(self.labels):
            mask = self.labels == label
            out[str(label)] = (int(mask.sum()), len(np.unique(self.sessions[mask])))
        return out


def _read_header(path):
    with open(path, newline="") as f:
        return next(csv.reader(f), [])


class DatasetWriter:
    def __init__(self, path):
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        new_file = not os.path.exists(path) or os.path.getsize(path) == 0
        if not new_file and _read_header(path) != COLUMNS:
            raise DatasetError(f"{path} 는 열 구성이 다른 예전 형식입니다. 다른 이름으로 옮기거나 지운 뒤 다시 수집하세요.")
        if not new_file:
            self._ensure_trailing_newline(path)
        self._f = open(path, "a", newline="")
        self._w = csv.writer(self._f)
        if new_file:
            self._w.writerow(COLUMNS)

    @staticmethod
    def _ensure_trailing_newline(path):
        """강제 종료로 마지막 줄이 잘렸으면 새 줄이 그 뒤에 붙지 않도록 줄바꿈을 넣음."""
        with open(path, "rb+") as f:
            f.seek(-1, os.SEEK_END)
            if f.read(1) not in (b"\n", b"\r"):
                f.write(b"\n")

    def write(self, session, label, hand):
        self._w.writerow([session, str(label), hand.handedness, f"{hand.score:.4f}"]
                         + [f"{v:.6f}" for v in hand.landmarks.reshape(-1)]
                         + [f"{v:.6f}" for v in hand.world.reshape(-1)])

    def flush(self):
        self._f.flush()

    def close(self):
        if not self._f.closed:
            self._f.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


class LandmarkDataset:
    def __init__(self, path, labels=None):
        """labels: 읽어들일 라벨 집합. None 이면 구판 Gesture (기존 동작)."""
        self.path = path
        self.labels = _KNOWN_LABELS if labels is None else set(label_values(labels))

    @property
    def exists(self):
        return os.path.exists(self.path) and os.path.getsize(self.path) > 0

    def _read(self, **kwargs):
        try:
            return pd.read_csv(self.path, on_bad_lines="skip", **kwargs)
        except (pd.errors.ParserError, pd.errors.EmptyDataError, UnicodeDecodeError) as e:
            raise DatasetError(f"{self.path} 를 읽을 수 없습니다 ({e}).") from e

    def load(self):
        if not self.exists:
            raise DatasetError(f"{self.path} 가 없습니다. collect_data.py를 먼저 실행하세요.")
        df = self._read()
        missing = set(COLUMNS) - set(df.columns)
        if missing:
            raise DatasetError(f"{self.path} 형식이 다릅니다 (없는 열 {len(missing)}개). 예전 형식이면 지우고 다시 수집하세요.")

        total = len(df)
        if total == 0:  # 헤더만 있는 파일 (수집을 시작하자마자 끈 경우)
            return Samples(np.empty((0, 21, 3), np.float32), np.empty((0, 21, 3), np.float32),
                           np.empty(0, object), np.empty(0, object), np.empty(0, int))
        coords = df[IMAGE_COLUMNS + WORLD_COLUMNS].apply(pd.to_numeric, errors="coerce")
        session = pd.to_numeric(df["session"], errors="coerce")
        ok = np.isfinite(coords.to_numpy(np.float64)).all(axis=1) & session.notna().to_numpy()
        ok &= df["label"].isin(self.labels).to_numpy() & df["handedness"].isin(["Left", "Right"]).to_numpy()
        if (bad := int((~ok).sum())):
            log.warning("%s: 깨졌거나 알 수 없는 줄 %d개를 건너뜁니다 (전체 %d줄).", self.path, bad, total)
        df, coords, session = df[ok], coords[ok], session[ok]
        if df.empty:
            raise DatasetError(f"{self.path} 에 쓸 수 있는 데이터가 없습니다.")
        return Samples(
            landmarks=coords[IMAGE_COLUMNS].to_numpy(np.float32).reshape(-1, 21, 3),
            world=coords[WORLD_COLUMNS].to_numpy(np.float32).reshape(-1, 21, 3),
            handedness=df["handedness"].to_numpy(),
            labels=df["label"].to_numpy(),
            sessions=session.astype(int).to_numpy(),
        )

    def next_session(self):
        if not self.exists:
            return 0
        sessions = pd.to_numeric(self._read(usecols=["session"])["session"], errors="coerce").dropna()
        return int(sessions.max()) + 1 if len(sessions) else 0

    def writer(self):
        return DatasetWriter(self.path)
