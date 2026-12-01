"""옆보기 웹캠 화면 표시: 꼬챙이 끝(빨간 점)과 막대 방향(초록 선), 과일 구멍. 보기 전용.

끝 위치는 config.yaml 의 marks 에 적어 두고, 기준 화면의 끝 주변 조각을 매 화면에서 다시 찾아 조금 움직인 것은 따라간다.
못 찾으면(가려졌거나 카메라가 크게 움직임) 속이 빈 원을 적어 둔 위치에 그린다.
"""
from pathlib import Path

import cv2
import numpy as np
import yaml

import webcam_marks
from webcam_marks import GREEN, RED

HERE = Path(__file__).resolve().parent


class SideMarker:
    def __init__(self, config_path: Path = HERE / "config.yaml") -> None:
        config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
        marks = config["marks"]
        reference = cv2.imread(str((config_path.parent / marks["reference_image"]).resolve()))
        if reference is None:
            raise FileNotFoundError(f"표시 기준 화면이 없다: {marks['reference_image']}")
        self._radius = tuple(config["hole_radius_px"])
        self._half, self._reach, self._score = marks["patch_half_px"], marks["search_px"], marks["min_score"]
        self._rods = {}
        for name, rod in marks["rods"].items():
            tip, low = np.array(rod["tip"], float), np.array(rod["low"], float)
            u, v = tip.astype(int)
            patch = reference[v - self._half:v + self._half, u - self._half:u + self._half].copy()
            self._rods[str(name)] = (tip, low - tip, patch)

    def locate(self, frame: np.ndarray, name: str):
        """(끝 위치, 이번 화면에서 찾았는가)."""
        tip, _, patch = self._rods[name]
        u, v = tip.astype(int)
        x0, y0 = max(0, u - self._half - self._reach), max(0, v - self._half - self._reach)
        window = frame[y0:v + self._half + self._reach, x0:u + self._half + self._reach]
        _, score, _, (px, py) = cv2.minMaxLoc(cv2.matchTemplate(window, patch, cv2.TM_CCOEFF_NORMED))
        if score < self._score:
            return tip, False
        return np.array([x0 + px + self._half + (tip[0] - u), y0 + py + self._half + (tip[1] - v)]), True

    def draw(self, frame: np.ndarray) -> np.ndarray:
        shown = frame.copy()
        tips = {}
        for name, (_, along, _) in self._rods.items():
            point, live = self.locate(frame, name)
            tips[name] = point
            cv2.line(shown, tuple((point - along * 0.3).astype(int)), tuple((point + along).astype(int)),
                     GREEN, 1, cv2.LINE_AA)
            cv2.circle(shown, tuple(point.astype(int)), 6, RED, -1 if live else 2, cv2.LINE_AA)
            cv2.putText(shown, name, (int(point[0]) + 28, int(point[1]) + 12), 0, 1.0, RED, 2, cv2.LINE_AA)
        webcam_marks.HOLE_RADIUS_PX = self._radius
        for u, v, radius in webcam_marks.find_holes(cv2.cvtColor(frame, cv2.COLOR_BGR2HSV), list(tips.values())):
            cv2.circle(shown, (int(u), int(v)), int(radius), (0, 255, 255), 1, cv2.LINE_AA)
            cv2.circle(shown, (int(u), int(v)), 4, RED, -1, cv2.LINE_AA)
        return shown
