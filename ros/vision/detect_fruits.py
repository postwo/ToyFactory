#!/usr/bin/env python3
"""스캔 사진 한 장에서 과일 5개(주황, 연두, 하양, 파랑, 빨강)의 화면 위치와 깊이를 찾는다.

색(HSV)으로 덩어리를 찾아 가장 큰 것을 그 과일로 본다. 하양은 틀 벽도 하얘서, 갈색 바닥(골판지)의
볼록 껍질 안쪽에서 가는 선(벽)을 지운 덩어리만 인정한다. 검출 코어는 카메라 서버 패키지(color_detector)에 한 벌 있고,
이 파일은 사진 읽기·표시 그림·결과 저장·출력을 맡는 ScanDetector 다.

사용:
  python3 detect_fruits.py scan_top          # results/scan_top_color.png, _depth.npy 를 읽음
결과: results/scan_top_fruits.png (표시 그림), scan_top_fruits.json, 터미널에 이름, 중심 픽셀, 깊이(mm), 넓이(px), 구멍이 위를 향하는지.
구멍 판정: 과일 색이 아닌 채로 덩어리에 둘러싸인 빈 곳을 구멍으로 본다. 구멍이 옆을 향해 눕혀진 과일은 위에서 안 보인다.
빨강은 구멍이 어두운 고무 마개 안에 있어서 아직 판정하지 않는다.

색 범위는 갈색 골판지 바닥에서 시험한 값이다. 조명이나 노출이 바뀌면 다시 맞춰야 한다.
"""
import sys
from typing import Dict, Optional

import cv2
import numpy as np

from camera_server_path import ensure_camera_server_on_path
from scan_store import ScanStore
from settings import VisionSettings

ensure_camera_server_on_path()
# 다른 도구(calib_motion 등)가 이 모듈에서 가져다 쓰는 이름들도 그대로 다시 내보낸다.
from glr_camera_server.color_detector import (BASE_WIDTH, COLORS, Blob, Hole, detect, detect_one,  # noqa: E402,F401
                                              detect_with_holes, find_hole, color_masks, raw_masks)

ORDER = ("orange", "lime", "white", "blue", "red")


class ScanDetector:
    def __init__(self, store: ScanStore) -> None:
        self.store = store

    @staticmethod
    def draw(bgr: np.ndarray, found: Dict[str, Blob]) -> np.ndarray:
        out = bgr.copy()
        z = out.shape[1] / BASE_WIDTH
        for b in found.values():
            c = COLORS[b.name]
            cv2.circle(out, (int(b.cx), int(b.cy)), int(18 * z), c, 2)
            cv2.drawMarker(out, (int(b.cx), int(b.cy)), c, cv2.MARKER_CROSS, int(14 * z), 2)
            org = (int(b.cx - 20 * z), int(b.cy - 24 * z))
            cv2.putText(out, b.name, org, cv2.FONT_HERSHEY_SIMPLEX, 0.6 * z, (0, 0, 0), 4)
            cv2.putText(out, b.name, org, cv2.FONT_HERSHEY_SIMPLEX, 0.6 * z, c, 2)
        return out

    @staticmethod
    def summarize(found: Dict[str, Blob], holes: Dict[str, Hole]) -> dict:
        summary = {}
        for k, v in found.items():
            d = vars(v).copy()
            h = holes.get(k)
            d["hole_up"] = None if (k == "red" or h is None) else bool(h.visible)  # 빨강은 구멍(어두운 고무 마개)을 아직 못 찾아 판정하지 않는다
            if d["hole_up"]:
                d["hole_pixel"] = [h.cx, h.cy]
            summary[k] = d
        return summary

    @staticmethod
    def report_lines(found: Dict[str, Blob], summary: dict) -> list:
        lines = []
        for key in ORDER:
            b = found.get(key)
            if b is None:
                lines.append(f"{key:7s} 못 찾음")
                continue
            state = summary[key]["hole_up"]
            hole = ("판정 안 함" if state is None else
                    ("위를 향함 (%.0f, %.0f)" % tuple(summary[key]["hole_pixel"]) if state else "위에서 안 보임(옆을 향하거나 눕혀짐)"))
            lines.append(f"{key:7s} 픽셀 ({b.cx:6.1f}, {b.cy:6.1f})  깊이 {b.depth_mm:6.0f} mm  넓이 {b.area} px  구멍: {hole}")
        return lines

    def run(self, tag: str) -> dict:
        scan = self.store.load(tag, require_depth=False)
        found = detect(scan.color, scan.depth)
        self.store.write_image(tag, "fruits.png", self.draw(scan.color, found))
        holes = {k: h for k, (_, h) in detect_with_holes(scan.color, scan.depth).items()}
        summary = self.summarize(found, holes)
        self.store.write_json(tag, "fruits.json", summary)
        for line in self.report_lines(found, summary):
            print(line)
        return summary


def main(argv: Optional[list] = None) -> None:
    argv = sys.argv[1:] if argv is None else argv
    tag = argv[0] if argv else "scan_top"
    try:
        ScanDetector(ScanStore(VisionSettings.from_env().results_dir)).run(tag)
    except FileNotFoundError as e:
        raise SystemExit(str(e))


if __name__ == "__main__":
    main()
