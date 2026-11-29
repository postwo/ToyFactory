"""키트박스 영역 밖의 검출을 버린다. 박스 밖 부품·흰 판을 과일로 잡는 오검출용.

영역은 특정 보는 자세(기본 scan_limo)의 화면에서 잰 다각형이라, 그 자세에서만 맞는다.
좌표는 화면 폭·높이에 대한 비율(0~1)이어서 해상도가 달라도 같은 값을 쓴다.
"""
from dataclasses import dataclass
from typing import Sequence, Tuple

import cv2
import numpy as np


@dataclass(frozen=True)
class BoxRoi:
    points: Tuple[Tuple[float, float], ...]   # 다각형 꼭짓점 (x 비율, y 비율)

    @classmethod
    def parse(cls, text: str) -> "BoxRoi":
        """'x,y;x,y;x,y' (비율) 를 읽는다."""
        try:
            points = tuple((float(x), float(y)) for x, y in (p.split(",") for p in text.split(";")))
        except ValueError as e:
            raise ValueError(f"키트박스 영역은 'x,y;x,y;x,y' 형식이어야 합니다: '{text}'") from e
        if len(points) < 3 or not all(0.0 <= v <= 1.0 for p in points for v in p):
            raise ValueError(f"키트박스 영역은 0~1 비율의 꼭짓점 3개 이상이어야 합니다: '{text}'")
        return cls(points)

    def pixels(self, width: int, height: int) -> np.ndarray:
        return np.array([(x * width, y * height) for x, y in self.points], np.float32)

    def contains(self, box: Sequence[float], width: int, height: int) -> bool:
        """검출 박스 (x0, y0, x1, y1) 의 가운데가 영역 안인가."""
        center = ((box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0)
        return cv2.pointPolygonTest(self.pixels(width, height), center, False) >= 0
