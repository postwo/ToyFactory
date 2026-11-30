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
"""
from __future__ import annotations

import argparse
import json
import os
import sys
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
    cv2.namedWindow(WINDOW, cv2.WINDOW_NORMAL)
    cv2.resizeWindow(WINDOW, 1152, 648)
    rclpy.init()
    s = CameraStream(settings, buffer_size=5)
    entries: List[dict] = []
    corr: dict = {}
    last_run, last_print, note = 0.0, 0.0, ""
    try:
        deadline = time.time() + 10
        while not s.has_frames():
            if time.time() > deadline:
                raise SystemExit("카메라 영상이 안 옵니다. realsense2_camera 노드와 ROS_DOMAIN_ID 를 확인하세요.")
            s.spin_once(0.1)
        while True:
            s.spin_once(0.01)
            if s.color is None or s.depth is None:
                continue
            color = s.color.copy()
            if time.time() - last_run >= a.every:
                last_run = time.time()
                frames = s.recent_depth(5)
                if frames:
                    ds = np.stack(frames).astype(float)
                    ds[ds == 0] = np.nan
                    with np.errstate(all="ignore"):
                        depth = np.nan_to_num(np.nanmedian(ds, 0)).astype(np.uint16)
                    try:
                        c_big, d_big = F.to_working_size(color, depth, (settings.color_width, settings.color_height))
                        entries, corr = W.analyze(c_big, d_big, a.pose)
                        note = ""
                    except (RuntimeError, SystemExit) as e:     # 골판지가 안 보임(자세가 다름) 등: 이전 결과를 지우고 이유를 보여 준다
                        entries, note = [], str(e)[:70]
            big = cv2.resize(color, (settings.color_width, settings.color_height))
            head = f"{a.pose}  재료 {len(entries)}개" + (f"  [{note}]" if note else "")
            shown = draw_entries(big, entries, font, head)
            cv2.imshow(WINDOW, cv2.resize(shown, None, fx=SHOW_SCALE, fy=SHOW_SCALE))
            if time.time() - last_print > 1.0:
                last_print = time.time()
                print(" | ".join(f"{e['fruit'] or '?'}({e['status']})" for e in entries) or f"(검출 없음) {note}")
            key = cv2.waitKey(1) & 0xFF
            if key == ord("q"):
                break
            if key == ord("s"):
                out = settings.results_dir / "kitting"
                out.mkdir(parents=True, exist_ok=True)
                stem = out / time.strftime("live_workbox_%Y%m%d_%H%M%S")
                cv2.imwrite(str(stem.with_suffix(".jpg")), shown)
                stem.with_suffix(".json").write_text(json.dumps({"pose": a.pose, "correction": corr, "items": entries},
                                                                 ensure_ascii=False, indent=1))
                print("저장", stem.with_suffix(".jpg"))
    finally:
        cv2.destroyAllWindows()
        s.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
