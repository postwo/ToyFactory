"""live_workbox 3번 모드: detect_view.py 와 같은 YOLO + 색 검증 상자 화면 (좌표 없음).

화면 프로그램의 python 에는 ultralytics 가 없어서, 이 파일을 ~/venvs/yolo 의 python 으로 따로 띄워 인식만 맡긴다.
주고받기: [JSON 한 줄 + 컬러 바이트 + 깊이 바이트] → [JSON 한 줄]. 두 python 의 numpy 버전이 달라 pickle 은 쓰지 않는다.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw

VISION = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(VISION))
YOLO_PYTHON = Path.home() / "venvs/yolo/bin/python"
# 이 화면의 인식 영역 (영상 비율). scan_limo 에서 키트박스 전체를 덮는다. 집기 코드가 쓰는 settings.box_roi 는 그대로다.
BOX_ROI = "0.252,0.567;0.723,0.686;0.723,0.883;0.231,0.772"
# 이 화면의 모델과 신뢰도 하한. 포도를 다시 학습한 모델이고, 하한은 빈 칸 오검출(0.41~0.49)을 버린다. 집기 코드의 모델은 그대로다.
WEIGHTS = VISION / "runs/fruit10_v3_grape/weights/best.pt"
MIN_CONF = 0.6
STATUS_RGB = {"ok": (0, 200, 0), "warn": (255, 215, 0), "corrected": (0, 200, 255), "uncertain": (255, 0, 0)}


class Detector:
    """인식 프로세스를 처음 부를 때 띄운다. 죽으면 다음 호출에서 다시 띄운다."""

    def __init__(self) -> None:
        self._proc = None

    def detect(self, color: np.ndarray, depth: np.ndarray) -> list:
        if self._proc is None or self._proc.poll() is not None:
            self._proc = subprocess.Popen([str(YOLO_PYTHON), str(Path(__file__).resolve())], stdin=subprocess.PIPE,
                                          stdout=subprocess.PIPE, env={**os.environ, "PYTHONNOUSERSITE": "1"})
        head = {"color": color.shape, "depth": depth.shape}
        self._proc.stdin.write((json.dumps(head) + "\n").encode() + color.tobytes() + depth.tobytes())
        self._proc.stdin.flush()
        line = self._proc.stdout.readline()
        if not line:
            raise RuntimeError("YOLO 프로세스가 끝났습니다 (터미널 출력을 보세요)")
        return json.loads(line)

    def close(self) -> None:
        if self._proc is not None and self._proc.poll() is None:
            self._proc.stdin.close()
            self._proc.wait(timeout=10)


def draw(color: np.ndarray, found: list, header: str, font, size=(1152, 648)) -> np.ndarray:
    """상자, 이름표, 키트박스 영역(흰 선)을 그려 size 로 줄인 BGR 화면."""
    from box_roi import BoxRoi
    from live_detect import draw_labeled_box
    img = Image.fromarray(cv2.cvtColor(color, cv2.COLOR_BGR2RGB))
    d = ImageDraw.Draw(img)
    for f in found:
        draw_labeled_box(d, f["box"], STATUS_RGB.get(f["status"], (255, 255, 255)),
                         f"{f['fruit']} {f['conf']:.2f} [{f['status']}] 색:{f['color']}", font)
    d.text((20, 14), header, fill=(255, 255, 255), font=font, stroke_width=3, stroke_fill=(0, 0, 0))
    shown = cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)
    h, w = shown.shape[:2]
    roi = BoxRoi.parse(BOX_ROI)
    cv2.polylines(shown, [roi.pixels(w, h).astype(np.int32)], True, (255, 255, 255), 2)
    return cv2.resize(shown, size, interpolation=cv2.INTER_AREA)


def serve() -> None:
    reply = os.fdopen(os.dup(1), "w")
    os.dup2(2, 1)                       # ultralytics 의 출력이 응답에 섞이지 않게
    from box_roi import BoxRoi
    from camera_server_path import ensure_camera_server_on_path
    from handeye import HandEye
    from settings import VisionSettings
    ensure_camera_server_on_path()
    from glr_camera_server.fruit_color import default_config
    from glr_camera_server.geometry import Intrinsics, TcpInCamera
    from glr_camera_server.pipeline import PerceptionPipeline
    from glr_camera_server.yolo_detector import YoloDetector

    settings, cfg = VisionSettings.from_env(), default_config()
    detector = YoloDetector(str(WEIGHTS), MIN_CONF)
    roi = BoxRoi.parse(BOX_ROI)
    pipeline = None
    stream = sys.stdin.buffer
    while True:
        line = stream.readline()
        if not line:
            return
        head = json.loads(line)
        color = np.frombuffer(stream.read(int(np.prod(head["color"]))), np.uint8).reshape(head["color"]).copy()
        depth = np.frombuffer(stream.read(int(np.prod(head["depth"])) * 2), np.uint16).reshape(head["depth"]).copy()
        h, w = color.shape[:2]
        if pipeline is None:
            k = HandEye.load(settings.handeye_path, width=w).k
            pipeline = PerceptionPipeline(Intrinsics(k["fx"], k["fy"], k["cx"], k["cy"], w), TcpInCamera(None), 0,
                                          detector, cfg.verifier(), cfg.policy())
        found = [{"box": [float(v) for v in x.extra["box"]], "fruit": x.name, "conf": float(x.confidence),
                  "status": x.status, "color": x.color_class}
                 for x in pipeline.process(color, depth) if roi.contains(x.extra["box"], w, h)]
        reply.write(json.dumps(found) + "\n")
        reply.flush()


if __name__ == "__main__":
    serve()
