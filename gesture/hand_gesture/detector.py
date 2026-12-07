"""MediaPipe 손 랜드마크 검출."""
import os
from dataclasses import dataclass

import cv2
import mediapipe as mp
import numpy as np
from mediapipe.tasks import python as mp_tasks
from mediapipe.tasks.python import vision

from .config import DetectorConfig
from .errors import ModelLoadError
from .labels import Direction

# 랜드마크 번호
WRIST = 0
THUMB = (1, 2, 3, 4)
INDEX = (5, 6, 7, 8)
MIDDLE = (9, 10, 11, 12)
RING = (13, 14, 15, 16)
PINKY = (17, 18, 19, 20)
FINGERS = (THUMB, INDEX, MIDDLE, RING, PINKY)
TIPS = tuple(f[-1] for f in FINGERS)
HAND_CONNECTIONS = [(c.start, c.end) for c in vision.HandLandmarksConnections.HAND_CONNECTIONS]


@dataclass(frozen=True)
class Hand:
    """검출된 손 하나."""

    landmarks: np.ndarray   # (21, 3) 화면 비율 좌표 x, y는 0~1. 그리기와 구역 판단용
    world: np.ndarray       # (21, 3) 손 중심 기준 미터 좌표. 특징값 계산용 (화면 비율·거리 영향 없음)
    handedness: str         # "Left" 또는 "Right"
    score: float = 1.0

    @property
    def bbox_area(self):
        return float(np.ptp(self.landmarks[:, 0]) * np.ptp(self.landmarks[:, 1]))

    def pointing_side(self, deadband=0.3):
        """검지가 가리키는 좌우. 화면 오른쪽 Direction.RIGHT, 왼쪽 LEFT, 거의 위·아래면 NONE.

        카메라 화면을 좌우 반전(flip)해 쓰면 화면의 좌우가 사용자 기준 좌우와 같음.
        """
        v = np.asarray(self.world)[INDEX[-1]] - np.asarray(self.world)[INDEX[0]]
        x = float(v[0] / (np.linalg.norm(v) + 1e-9))
        return Direction.NONE if abs(x) < deadband else (Direction.RIGHT if x > 0 else Direction.LEFT)

    @property
    def center(self):
        """화면 비율 좌표의 손 중심 (x, y). 웹캠 구역 판단에 씀."""
        return tuple(self.landmarks[:, :2].mean(axis=0))


def largest_hand(hands):
    """여러 손 중 화면에 가장 크게 보이는 손 (계획안 9장: 손이 둘이면 큰 손 하나만)."""
    return max(hands, key=lambda h: h.bbox_area, default=None)


class HandDetector:
    """MediaPipe Hand Landmarker (VIDEO 모드: 이전 프레임 위치를 추적해 매 프레임 전체 검출보다 빠름)."""

    def __init__(self, config=None):
        self.config = config or DetectorConfig()
        if not os.path.exists(self.config.model_path):
            raise ModelLoadError(f"{self.config.model_path} 가 없습니다. README의 다운로드 명령을 실행하세요.")
        options = vision.HandLandmarkerOptions(
            base_options=mp_tasks.BaseOptions(model_asset_path=self.config.model_path),
            running_mode=vision.RunningMode.VIDEO,
            num_hands=self.config.num_hands,
            min_hand_detection_confidence=self.config.min_detection_confidence,
            min_hand_presence_confidence=self.config.min_presence_confidence,
            min_tracking_confidence=self.config.min_tracking_confidence,
        )
        try:
            self._landmarker = vision.HandLandmarker.create_from_options(options)
        except Exception as e:  # 파일이 깨졌거나 다른 모델 파일인 경우
            raise ModelLoadError(f"{self.config.model_path} 를 불러올 수 없습니다 ({e}). 다시 다운로드하세요.") from e
        self._last_ms = -1

    def detect(self, image_bgr, timestamp):
        """BGR 이미지와 시각(초) → 검출된 Hand 목록."""
        if self._landmarker is None:
            raise RuntimeError("이미 닫힌 HandDetector입니다.")
        if image_bgr is None or image_bgr.ndim != 3 or image_bgr.shape[2] != 3 or image_bgr.size == 0:
            raise ValueError("BGR 3채널 이미지가 필요합니다.")
        ms = int(timestamp * 1000)
        if ms <= self._last_ms:  # VIDEO 모드는 타임스탬프가 반드시 증가해야 함
            ms = self._last_ms + 1
        self._last_ms = ms
        rgb = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2RGB)
        result = self._landmarker.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), ms)
        swap = {"Left": "Right", "Right": "Left"} if self.config.swap_handedness else {}
        hands = []
        for lms, wlms, hd in zip(result.hand_landmarks, result.hand_world_landmarks, result.handedness):
            if len(lms) != 21 or len(wlms) != 21 or not hd:
                continue
            hands.append(Hand(
                landmarks=np.array([[p.x, p.y, p.z] for p in lms], dtype=np.float32),
                world=np.array([[p.x, p.y, p.z] for p in wlms], dtype=np.float32),
                handedness=swap.get(hd[0].category_name, hd[0].category_name),
                score=float(hd[0].score),
            ))
        return hands

    def close(self):
        if self._landmarker is not None:
            self._landmarker.close()
            self._landmarker = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
