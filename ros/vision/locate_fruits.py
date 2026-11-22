#!/usr/bin/env python3
"""스캔 자세에서 찍은 사진의 과일을 로봇 좌표(작업 좌표계 0, mm)로 바꿔 출력한다.

사진은 capture_scan.py <이름> 으로 찍는다. 이때 팔이 같은 이름의 저장된 자세(taught_poses.csv)에
있어야 한다. 보정값은 handeye.json (카메라를 손목에서 건드리면 다시 구해야 함).

  PYTHONNOUSERSITE=1 python3 locate_fruits.py scan_top [scan_bottom ...]
결과: results/<이름>_positions.json 에 과일별 x, y, z
"""
import csv
import json
import sys
from pathlib import Path

import cv2
import numpy as np

from detect_fruits import detect
from handeye import HandEye
from settings import VisionSettings

FLOOR_Z = -60.0       # 바닥 높이 [mm] (손가락 끝을 바닥에 대 보고 잰 값)
MAX_FRUIT_TOP = 70.0  # 바닥에서 이만큼보다 높은 곳에서 찾은 덩어리는 과일이 아니라고 본다 [mm]
POSE_FILE = Path(__file__).resolve().parent.parent / "manipulator" / "taught_poses.csv"


def taught_tcp(name: str):
    with open(POSE_FILE) as f:
        for row in csv.DictReader(f):
            if row["name"] == name:
                return [float(row[c]) for c in ("x", "y", "z")], [float(row[c]) for c in ("rx", "ry", "rz")]
    raise SystemExit(f"저장된 자세가 없습니다: {name}")


def locate(name: str, tag: str = None, hand_eye: HandEye = None) -> dict:
    """tag 는 사진 파일 이름(기본 name). name 은 사진을 찍은 자세 이름."""
    results = VisionSettings.from_env().results_dir
    tag = tag or name
    bgr = cv2.imread(str(results / f"{tag}_color.png"))
    hand_eye = hand_eye or HandEye.load(width=bgr.shape[1])
    depth = np.load(results / f"{tag}_depth.npy")
    xyz, rpy = taught_tcp(name)
    out = {}
    for fruit, b in detect(bgr, depth).items():
        if b.depth_mm == b.depth_mm:  # nan 제외
            p = hand_eye.to_base(b.cx, b.cy, b.depth_mm, xyz, rpy)
            if FLOOR_Z - 30 < p[2] < FLOOR_Z + MAX_FRUIT_TOP:  # 틀 밖 흰 물체 같은 오검출을 거른다
                out[fruit] = p
    return out


def main():
    for name in sys.argv[1:] or ["scan_top"]:
        found = locate(name)
        print(f"== {name}")
        for fruit in ("orange", "lime", "white", "blue", "red"):
            if fruit in found:
                p = found[fruit]
                print(f"{fruit:7s} x {p[0]:8.1f}  y {p[1]:8.1f}  z {p[2]:7.1f}")
        results = VisionSettings.from_env().results_dir
        (results / f"{name}_positions.json").write_text(json.dumps({k: v.tolist() for k, v in found.items()}, indent=1))


if __name__ == "__main__":
    main()
