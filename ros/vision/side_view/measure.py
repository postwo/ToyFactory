#!/usr/bin/env python3
"""옆보기 웹캠 삽입의 명령줄. 로봇에 접속하지 않는다 (팔은 C++ 도구로 옮기고, 그때의 TCP 를 인자로 준다).

  python3 measure.py sample <x> <y> <z> --hint <u> <v>   # 지금 화면의 구멍을 찾아 표본에 추가
  python3 measure.py solve                               # 모델을 맞추고 목표 x, y 와 불확실성 출력
  python3 measure.py reset                               # 표본 삭제 (카메라를 옮겼거나 과일을 다시 집었을 때)

설정은 config.yaml (환경 변수 GLR_SIDE_VIEW_CONFIG 로 다른 파일).
"""
import argparse
import csv
import os
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import yaml

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import camera_model  # noqa: E402
import webcam_marks  # noqa: E402


def load_config() -> dict:
    path = Path(os.environ.get("GLR_SIDE_VIEW_CONFIG") or HERE / "config.yaml")
    config = yaml.safe_load(path.read_text())
    config["samples_file"] = (path.parent / config["samples_file"]).resolve()
    return config


def hole_pixel(config: dict, hint) -> np.ndarray:
    """새 화면 몇 장에서 hint 근처 구멍의 중앙값. 못 찾으면 SystemExit."""
    webcam_marks.HOLE_RADIUS_PX = tuple(config["hole_radius_px"])
    found, frames, last = [], 0, 0.0
    deadline = time.time() + config["frame_timeout_s"]
    while frames < config["frame_count"] and time.time() < deadline:
        stamp = os.path.getmtime(config["frame_file"])
        if stamp == last or time.time() - stamp > 2:
            time.sleep(0.1)
            continue
        frame = cv2.imread(config["frame_file"])
        if frame is None:
            continue
        last, frames = stamp, frames + 1
        holes = webcam_marks.find_holes(cv2.cvtColor(frame, cv2.COLOR_BGR2HSV), [tuple(hint)])
        near = [h for h in holes if np.hypot(h[0] - hint[0], h[1] - hint[1]) <= config["max_jump_px"]]
        if near:
            found.append(min(near, key=lambda h: np.hypot(h[0] - hint[0], h[1] - hint[1]))[:2])
    if frames < config["frame_count"]:
        raise SystemExit("웹캠 영상이 멈췄습니다")
    if len(found) < config["frame_count"] // 2 + 1:
        raise SystemExit(f"구멍을 찾지 못했습니다 ({len(found)}/{frames})")
    return np.median(np.array(found), axis=0)


def read_samples(path: Path):
    if not path.exists():
        return np.empty((0, 3)), np.empty((0, 2))
    data = np.array([[float(v) for v in row] for row in csv.reader(path.open())])
    return data[:, :3], data[:, 3:]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    sample = commands.add_parser("sample")
    sample.add_argument("xyz", type=float, nargs=3)
    sample.add_argument("--hint", type=float, nargs=2, required=True)
    commands.add_parser("solve")
    commands.add_parser("reset")
    args = parser.parse_args()
    config = load_config()
    path = config["samples_file"]

    if args.command == "reset":
        path.unlink(missing_ok=True)
        print("표본 삭제")
    elif args.command == "sample":
        pixel = hole_pixel(config, args.hint)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", newline="") as out:
            csv.writer(out).writerow([*args.xyz, round(float(pixel[0]), 2), round(float(pixel[1]), 2)])
        print(f"{pixel[0]:.1f} {pixel[1]:.1f}")
    else:
        points, pixels = read_samples(path)
        if config["rod_tip_px"] is None:
            raise SystemExit("config.yaml 의 rod_tip_px 를 먼저 채우세요")
        size, tip, z = tuple(config["image_size"]), config["rod_tip_px"], config["contact_z"]
        model = camera_model.fit(points, pixels, size)
        x, y = model.target_at(tip, z)
        by_noise, by_height = camera_model.uncertainty(points, pixels, size, tip, z)
        print(f"표본 {len(points)}개, 초점 {model.focal_px:.0f} px, 맞춤 오차 {model.rms_px:.2f} px")
        print(f"목표 TCP x {x:.2f} y {y:.2f} (닿는 높이 z {z})")
        print(f"불확실성: 픽셀 잡음 1px -> {by_noise:.1f} mm, 닿는 높이 3mm 틀림 -> {by_height:.1f} mm")


if __name__ == "__main__":
    main()
