#!/usr/bin/env python3
"""작업박스 재료 인식 화면 (키팅용). 카메라 영상 위에 재료 이름·상태·로봇 좌표를 계속 그린다. 팀의 live_detect.py(YOLO)와 별개다.

YOLO 가 새 박스 자리에서 포도·레몬·오렌지·수박을 놓치고 박스 밖에 오검출을 내서, 키팅이 쓰는 깊이+색 방식(workbox_vision.py ←
find_items.py, pick_item.py)으로 보여 준다. 박스 안쪽(골판지 영역)만 보므로 박스 밖 오검출이 없다.

실행 (realsense2_camera 노드가 켜져 있고, 팔이 scan_workbox_r 에 있어야 위치가 맞다. ultralytics 필요 없음):
  source /opt/ros/humble/setup.bash && export ROS_DOMAIN_ID=<카메라 노드와 같은 값>
  cd ros/vision && PYTHONNOUSERSITE=1 python3 kitting/live_workbox.py [--pose scan_workbox_r] [--every 1.0]

화면: 동그라미 색 = 상태 (초록 ok, 노랑 unsure = 색이 애매하지만 1등이 확실, 빨강 uncertain = 종류 모름).
      글자 = 재료 이름 (x, y) [mm, FR5 작업 좌표계 0, 보정 포함]. 구멍이 안 보이면 이름 앞에 ◌.
  s : 지금 화면과 목록(JSON)을 results/kitting/ 에 저장   q : 종료

구조 (2026-12-01): 인식(깊이 5장 median + analyze, 약 1.2 초)은 백그라운드 스레드에서 돌고, 화면 루프는 새 영상이 올 때와
인식 결과가 바뀔 때만 표시 크기(1152x648)에서 가볍게 그린다. 예전에는 인식이 화면 루프 안이라 인식마다 영상이 멈췄다.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
from pathlib import Path
from typing import List

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import workbox_vision as W  # noqa: E402

WINDOW = "작업박스 재료 (q 종료, s 저장)"
STATUS_RGB = {"ok": (0, 200, 0), "unsure": (255, 200, 0), "uncertain": (255, 0, 0)}
FONT_CANDIDATES = ("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
                   "/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf")
RADIUS_PX = 48        # 1920x1080 기준 동그라미 반지름
SHOW_SCALE = 0.6


def find_font(size: int):
    for path in FONT_CANDIDATES:
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
    return None


def label_of(e: dict) -> str:
    name = W.NAMES_KO.get(e["fruit"], "?")
    return f"{name} ({e['x']:.0f}, {e['y']:.0f})"


def draw_entries(bgr: np.ndarray, entries: List[dict], font, header: str = "") -> np.ndarray:
    """재료마다 동그라미와 이름표를 그린다 (영상 크기 1920x1080 기준 좌표). header 는 왼쪽 위 제목."""
    img = Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
    d = ImageDraw.Draw(img)
    if header:
        d.text((20, 14), header, fill=(255, 255, 255), font=font, stroke_width=3, stroke_fill=(0, 0, 0))
    for e in entries:
        u, v = e["px"]
        rgb = STATUS_RGB.get(e["status"], (255, 255, 255))
        d.ellipse((u - RADIUS_PX, v - RADIUS_PX, u + RADIUS_PX, v + RADIUS_PX), outline=rgb, width=5)
        text = label_of(e)
        if font is not None:
            d.text((u - RADIUS_PX, max(0, v - RADIUS_PX - 44)), text, fill=rgb, font=font, stroke_width=3, stroke_fill=(0, 0, 0))
        else:
            d.text((u - RADIUS_PX, max(0, v - RADIUS_PX - 20)), f"{e['fruit'] or '?'} ({e['x']:.0f},{e['y']:.0f})", fill=rgb)
    return cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)


class Recognizer(threading.Thread):
    """work() 를 every 초 간격으로 계속 돌리는 백그라운드 스레드. 화면 루프는 latest() 로 결과만 읽는다 (Lock 하나)."""

    def __init__(self, work, every: float):
        super().__init__(daemon=True)
        self._work, self._every = work, every
        self._lock = threading.Lock()
        self._res, self._ver = None, 0
        self._stop = threading.Event()

    def run(self) -> None:
        while not self._stop.is_set():
            t0 = time.monotonic()
            res = self._work()
            if res is not None:
                with self._lock:
                    self._res, self._ver = res, self._ver + 1
            self._stop.wait(max(0.05, self._every - (time.monotonic() - t0)))

    def latest(self):
        with self._lock:
            return self._ver, self._res

    def stop(self) -> None:
        self._stop.set()


def median_depth(frames: List[np.ndarray]) -> np.ndarray:
    """깊이 여러 장의 픽셀별 median (0 = 값 없음은 뺀다). np.nanmedian 은 1080p 5장에 약 0.5 초라, 정렬해서 가운데 값을 고른다.
    유효한 값이 짝수 개면 아래쪽 가운데 값을 쓴다 (nanmedian 은 두 가운데 값의 평균, 차이는 몇 mm 이하)."""
    st = np.sort(np.where(np.stack(frames) == 0, np.uint16(65535), np.stack(frames)), axis=0)
    n = (st != 65535).sum(0)
    mid = np.take_along_axis(st, np.clip((n - 1) // 2, 0, len(frames) - 1)[None], 0)[0]
    return np.where(n == 0, 0, mid).astype(np.uint16)


def make_overlay(entries: List[dict], header: str, font, size=(1152, 648), full=(1920, 1080)):
    """원, 이름표, 제목을 투명 오버레이로 한 번 그려 둔다 (인식 결과가 바뀔 때만). 좌표는 full(1080p) 기준 → size 로 줄인다.
    돌려주는 것: (칠할 픽셀 인덱스, 그 자리의 BGR, 그 자리의 알파 0~1). 프레임마다 이 픽셀만 덮어쓴다."""
    w, h = size
    k = w / full[0]
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if header:
        d.text((int(20 * k), int(14 * k)), header, fill=(255, 255, 255, 255), font=font, stroke_width=2, stroke_fill=(0, 0, 0, 255))
    for e in entries:
        u, v = e["px"][0] * k, e["px"][1] * k
        r = RADIUS_PX * k
        rgb = STATUS_RGB.get(e["status"], (255, 255, 255)) + (255,)
        d.ellipse((u - r, v - r, u + r, v + r), outline=rgb, width=3)
        text = label_of(e)
        if font is not None:
            d.text((u - r, max(0, v - r - 30)), text, fill=rgb, font=font, stroke_width=2, stroke_fill=(0, 0, 0, 255))
        else:
            d.text((u - r, max(0, v - r - 14)), f"{e['fruit'] or '?'} ({e['x']:.0f},{e['y']:.0f})", fill=rgb)
    arr = np.array(img)
    idx = np.nonzero(arr[..., 3])
    bgr = arr[..., [2, 1, 0]][idx].astype(np.float32)
    alpha = (arr[..., 3][idx].astype(np.float32) / 255.0)[:, None]
    return idx, bgr, alpha


def compose(frame_bgr: np.ndarray, overlay, size=(1152, 648)) -> np.ndarray:
    """영상 프레임을 표시 크기로 줄이고 오버레이 픽셀만 덮는다."""
    shown = cv2.resize(frame_bgr, size, interpolation=cv2.INTER_AREA)
    idx, bgr, alpha = overlay
    if len(idx[0]):
        shown[idx] = (bgr * alpha + shown[idx].astype(np.float32) * (1.0 - alpha)).astype(np.uint8)
    return shown


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pose", default=W.POSE, help="찍는 자세 이름 (taught_poses.csv)")
    ap.add_argument("--every", type=float, default=1.0, help="인식을 다시 하는 간격 [초] (그림은 영상마다 새로 그린다)")
    a = ap.parse_args()

    import rclpy
    from camera_stream import CameraStream
    import find_items as F
    from settings import VisionSettings
    settings = VisionSettings.from_env()
    font = find_font(34)
    font_small = find_font(21)      # 표시 크기(0.6배)에서 바로 그리는 글자
    cv2.namedWindow(WINDOW, cv2.WINDOW_NORMAL)
    cv2.resizeWindow(WINDOW, 1152, 648)
    rclpy.init()
    s = CameraStream(settings, buffer_size=5)
    state = {"entries": [], "corr": {}, "note": ""}

    def work():
        """인식 한 번 (스레드). 깊이 5장 median 과 analyze 가 합쳐 약 1.2 초라 화면 루프에서 떼어 냈다."""
        color = s.color
        frames = s.recent_depth(5)
        if color is None or not frames:
            return None
        color = color.copy()
        depth = median_depth(frames)
        try:
            c_big, d_big = F.to_working_size(color, depth, (settings.color_width, settings.color_height))
            entries, corr = W.analyze(c_big, d_big, a.pose)
            return entries, corr, "", c_big
        except (RuntimeError, SystemExit) as e:     # 골판지가 안 보임(자세가 다름) 등: 이전 결과를 지우고 이유를 보여 준다
            return [], {}, str(e)[:70], None

    try:
        deadline = time.time() + 10
        while not s.has_frames():
            if time.time() > deadline:
                raise SystemExit("카메라 영상이 안 옵니다. realsense2_camera 노드와 ROS_DOMAIN_ID 를 확인하세요.")
            s.spin_once(0.1)
        rec = Recognizer(work, a.every)
        rec.start()
        last_color, last_ver, overlay, shown, last_print = None, -1, None, None, 0.0
        while True:
            s.spin_once(0.03)
            color = s.color
            ver, res = rec.latest()
            new_result = ver != last_ver
            if new_result and res is not None:
                state["entries"], state["corr"], state["note"] = res[0], res[1], res[2]
                head = f"{a.pose}  재료 {len(state['entries'])}개" + (f"  [{state['note']}]" if state["note"] else "")
                overlay = make_overlay(state["entries"], head, font_small)
                last_ver = ver
            if color is not None and overlay is not None and (color is not last_color or new_result):
                last_color = color
                shown = compose(color, overlay)
                cv2.imshow(WINDOW, shown)
            elif color is not None and overlay is None and color is not last_color:     # 첫 인식 전: 영상만
                last_color = color
                cv2.imshow(WINDOW, cv2.resize(color, (1152, 648), interpolation=cv2.INTER_AREA))
            if time.time() - last_print > 1.0:
                last_print = time.time()
                print(" | ".join(f"{e['fruit'] or '?'}({e['status']})" for e in state["entries"]) or f"(검출 없음) {state['note']}")
            key = cv2.waitKey(5) & 0xFF
            if key == ord("q"):
                break
            if key == ord("s") and res is not None:
                out = settings.results_dir / "kitting"
                out.mkdir(parents=True, exist_ok=True)
                stem = out / time.strftime("live_workbox_%Y%m%d_%H%M%S")
                big = res[3] if len(res) > 3 and res[3] is not None else cv2.resize(color, (settings.color_width, settings.color_height))
                full = draw_entries(big, state["entries"], font, f"{a.pose}  재료 {len(state['entries'])}개")
                cv2.imwrite(str(stem.with_suffix(".jpg")), full)
                stem.with_suffix(".json").write_text(json.dumps({"pose": a.pose, "correction": state["corr"], "items": state["entries"]},
                                                                 ensure_ascii=False, indent=1))
                print("저장", stem.with_suffix(".jpg"))
    finally:
        try:
            rec.stop()
        except NameError:
            pass
        cv2.destroyAllWindows()
        s.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
