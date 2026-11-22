#!/usr/bin/env python3
"""바닥 표시점 티칭 화면: 손목 카메라로 그리퍼 끝을 보면서 바닥의 표시에 맞추고 키로 자세를 저장한다.

그리퍼 끝(TCP)은 카메라에 붙어 있어서 화면의 같은 자리에 보인다. 그 자리를 십자(+)로 표시하고,
십자 주변을 확대한 창을 함께 보여 줘서 꼭짓점과 맞추기 쉽게 한다.

  클릭   : 십자 위치를 클릭한 점으로 옮기고 저장 (그리퍼 두 손가락 끝 가운데를 클릭)
  r      : 지금 자세를 ref_1, ref_2, ... 로 차례로 저장 (손가락 끝이 바닥 표시에 닿았을 때)
  u      : 마지막으로 저장한 번호를 다시 덮어쓰기 위해 번호를 하나 되돌림 (ref_N 은 덮어씀)
  s      : 현재 화면 저장 (results/corner_<이름>.png)
  q      : 종료

꼭짓점을 맞출 때는 손가락 끝이 틀 바닥 가까이 오게 내린다. 높이가 다르면 시차 때문에 십자와 꼭짓점이
같은 점이 아니다. 자세 저장은 C++ pose_tool 을 호출한다 (로봇 통신은 C++ 이 맡는다).

실행 (카메라 노드가 켜져 있어야 함):
  PYTHONNOUSERSITE=1 python3 corner_teach.py
"""
import json
import os
import subprocess
import time
from pathlib import Path

import cv2
import numpy as np
import rclpy

from camera_stream import CameraStream
from settings import VisionSettings

WINDOW = "corner_teach"
ZOOM_HALF, ZOOM_SCALE = 40, 5  # 십자 주변 80x80 px 를 5배 확대
COLOR_CROSS, COLOR_OK, COLOR_MSG = (0, 255, 255), (0, 255, 0), (255, 255, 0)

_HERE = Path(__file__).resolve().parent
_MANIPULATOR_DIR = _HERE.parent / "manipulator"
POSE_TOOL = Path(os.environ.get("FR5_POSE_TOOL") or _MANIPULATOR_DIR / "build" / "pose_tool")


def put_text(img, text, org, color=(255, 255, 255), scale=0.7):
    cv2.putText(img, text, org, cv2.FONT_HERSHEY_SIMPLEX, scale, (0, 0, 0), 4)
    cv2.putText(img, text, org, cv2.FONT_HERSHEY_SIMPLEX, scale, color, 2)


class CornerTeach:
    def __init__(self, settings: VisionSettings, stream: CameraStream):
        self.settings = settings
        self.stream = stream
        self.tip_file = settings.results_dir / "tip_pixel.json"
        self.tip = self._load_tip()
        self.saved: list = []  # 이번에 저장한 ref 이름 순서
        self.next_index = 1
        self.message = ""

    # ── 십자 위치 ──
    def _load_tip(self):
        try:
            return list(json.loads(self.tip_file.read_text())["tip"])
        except (OSError, ValueError, KeyError):
            return [424, 200]  # 처음 값. 클릭으로 그리퍼 끝에 맞춘다

    def _save_tip(self) -> None:
        self.settings.results_dir.mkdir(parents=True, exist_ok=True)
        self.tip_file.write_text(json.dumps({"tip": self.tip}))

    def _on_mouse(self, event, x, y, *_):
        if event == cv2.EVENT_LBUTTONDOWN:
            self.tip[:] = [x, y]
            self._save_tip()
            self.message = f"십자 위치 저장 ({x}, {y})"

    # ── 자세 저장 (C++ pose_tool) ──
    def _save_pose(self, name: str) -> None:
        if not POSE_TOOL.exists():
            self.message = f"pose_tool 없음: {POSE_TOOL}"
            return
        try:
            result = subprocess.run([str(POSE_TOOL), "save", name], cwd=POSE_TOOL.parent.parent,
                                    capture_output=True, text=True, timeout=20)
        except subprocess.TimeoutExpired:
            self.message = f"{name} 저장 시간 초과"
            return
        print(result.stdout + result.stderr, flush=True)
        if result.returncode == 0:
            if name not in self.saved:
                self.saved.append(name)
            self.message = f"{name} 저장됨"
        else:
            self.message = f"{name} 저장 실패 (터미널 확인)"

    # ── 그리기 ──
    def _compose(self) -> np.ndarray:
        img = self.stream.color.copy()
        h, w = img.shape[:2]
        tx, ty = self.tip
        cv2.line(img, (tx - 25, ty), (tx + 25, ty), COLOR_CROSS, 1)
        cv2.line(img, (tx, ty - 25), (tx, ty + 25), COLOR_CROSS, 1)
        cv2.circle(img, (tx, ty), 6, COLOR_CROSS, 1)

        x0, y0 = max(0, min(w - 2 * ZOOM_HALF, tx - ZOOM_HALF)), max(0, min(h - 2 * ZOOM_HALF, ty - ZOOM_HALF))
        crop = self.stream.color[y0:y0 + 2 * ZOOM_HALF, x0:x0 + 2 * ZOOM_HALF]
        zoom = cv2.resize(crop, None, fx=ZOOM_SCALE, fy=ZOOM_SCALE, interpolation=cv2.INTER_NEAREST)
        zc = ((tx - x0) * ZOOM_SCALE, (ty - y0) * ZOOM_SCALE)
        cv2.drawMarker(zoom, zc, COLOR_CROSS, cv2.MARKER_CROSS, 40, 1)
        zh, zw = zoom.shape[:2]
        img[h - zh - 10:h - 10, w - zw - 10:w - 10] = zoom
        cv2.rectangle(img, (w - zw - 10, h - zh - 10), (w - 10, h - 10), COLOR_CROSS, 1)

        put_text(img, f"saved: {', '.join(self.saved[-6:]) or '-'}", (10, 28), COLOR_OK, 0.6)
        put_text(img, f"r: save as ref_{self.next_index}   u: undo number   click=cross  s:snap  q:quit",
                 (10, h - 40), scale=0.6)
        if self.message:
            put_text(img, self.message, (10, h - 12), COLOR_MSG, 0.6)
        return img

    def run(self) -> None:
        cv2.namedWindow(WINDOW)
        cv2.setMouseCallback(WINDOW, self._on_mouse)
        while True:
            self.stream.spin_once()
            if not self.stream.has_frames():
                continue
            image = self._compose()
            cv2.imshow(WINDOW, image)
            key = cv2.waitKey(1) & 0xFF
            if key == ord("q"):
                break
            if key == ord("r"):
                self._save_pose(f"ref_{self.next_index}")
                if self.saved and self.saved[-1] == f"ref_{self.next_index}":
                    self.next_index += 1
            if key == ord("u") and self.next_index > 1:
                self.next_index -= 1
                self.message = f"다음 저장은 ref_{self.next_index} (덮어씀)"
            if key == ord("s"):
                self.settings.results_dir.mkdir(parents=True, exist_ok=True)
                path = self.settings.results_dir / f"corner_{time.strftime('%H%M%S')}.png"
                cv2.imwrite(str(path), image)
                self.message = f"saved {path.name}"
        cv2.destroyAllWindows()


def main():
    settings = VisionSettings.from_env()
    rclpy.init()
    stream = CameraStream(settings)
    try:
        CornerTeach(settings, stream).run()
    finally:
        stream.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()
