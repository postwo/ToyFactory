"""YOLO 과일 검출 래퍼 (카메라 서버 전용). ultralytics 는 쓰는 순간에만 불러온다.

ultralytics·CUDA torch 는 시스템 파이썬에 없고 ~/venvs/yolo 에 있다. 카메라 서버를 그 가상환경 파이썬으로 실행한다:
  source /opt/ros/humble/setup.bash && ~/venvs/yolo/bin/python -m glr_camera_server.camera_server_node
"""
from dataclasses import dataclass
from typing import List

import numpy as np


@dataclass
class YoloBox:
    name: str                     # YOLO 클래스 이름(한글, classes.txt)
    conf: float
    box: "tuple"                  # (x0, y0, x1, y1) 픽셀


class YoloDetector:
    def __init__(self, model_path: str, conf: float = 0.5, imgsz: int = 960, device=None) -> None:
        try:
            from ultralytics import YOLO
        except ImportError as e:
            raise RuntimeError("ultralytics 가 없다. ~/venvs/yolo 의 파이썬으로 카메라 서버를 실행해야 한다") from e
        self._model = YOLO(model_path)
        self.conf, self.imgsz, self.device = conf, imgsz, device

    def detect(self, bgr: np.ndarray) -> List[YoloBox]:
        r = self._model.predict(bgr, imgsz=self.imgsz, conf=self.conf, device=self.device, verbose=False)[0]
        return [YoloBox(self._model.names[int(b.cls)], float(b.conf), tuple(float(v) for v in b.xyxy[0])) for b in r.boxes]
