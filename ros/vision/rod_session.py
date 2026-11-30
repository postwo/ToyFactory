#!/usr/bin/env python3
"""공정 시작 때 꼬챙이 위치를 한 번 재서 저장한다. servo_tool 이 공정이 끝날 때까지 이 값을 쓴다.

순서 (과일을 집기 전, 두 막대가 빈 상태, 그리퍼도 빈 상태):
  1) pose_tool goto view_rods_1129 --confirm-motion     (ros/manipulator, 이 스크립트는 로봇에 접속하지 않는다)
  2) webcam_view.py 창을 켠 채  python rod_session.py measure
  3) 과일 작업 ... 끝나면        python rod_session.py end

재는 것: 손목 D435 의 막대 끝 base x, y 와 고정 웹캠 화면의 막대 끝 이동. 둘이 서로 맞지 않거나
카메라가 움직였으면 저장하지 않는다. 막대를 건드리면 다시 잰다.
"""
import argparse
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import yaml

from handeye import HandEye
from settings import VisionSettings
from taught_poses import TaughtPoses

HERE = Path(__file__).resolve().parent
CONFIG = HERE.parent / "manipulator" / "config" / "below_view.yaml"
SESSION = HERE / "results" / "rod_session.yaml"
VIEW_POSE = "view_rods_1129"
TIP_Z = 174.0                       # 막대 끝 높이 [mm]: D435 는 가는 막대의 깊이를 못 잡아 이 평면과의 교점을 쓴다
# 번호: (D435 화면에서 막대 끝의 대략 위치, 화면에서 끝이 향하는 방향)
D435_RODS = {1: ((804, 518), (0.83, -0.55)), 2: ((453, 326), (0.12, -1.0))}
D435_FRAMES = 5
D435_SPREAD_MAX_MM = 1.5
MOVE_MAX_MM = 12.0                  # 기준에서 이보다 옮겨졌으면 저장 자세가 맞지 않으므로 중단
MOVE_WARN_MM = 3.0
AGREE_MAX_PX = 15.0                 # D435 이동량으로 예상한 화면 이동과 웹캠에서 본 이동의 차이 (약 2.5 mm)
CAMERA_SHIFT_MAX_PX = 2.5
WALL_PATCH = (230, 350, 150, 200)   # 웹캠 화면에서 움직이지 않는 곳 x, y, w, h


def find_end(bgr: np.ndarray, hint, direction) -> tuple:
    """D435 화면에서 나무색 막대의 끝 윗면 중심 (u, v)."""
    d = np.array(direction, float) / np.linalg.norm(direction)
    hu, hv = hint
    hsv = cv2.cvtColor(bgr[hv - 35:hv + 36, hu - 35:hu + 36], cv2.COLOR_BGR2HSV)
    wood = ((hsv[..., 0] >= 6) & (hsv[..., 0] <= 24) & (hsv[..., 1] > 55) & (hsv[..., 2] > 80)).astype(np.uint8)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(wood)
    if count < 2 or stats[1:, cv2.CC_STAT_AREA].max() < 100:
        raise SystemExit(f"D435 화면의 {hint} 근처에서 막대를 찾지 못했습니다")
    vs, us = np.nonzero(labels == 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA])))
    us, vs = us + hu - 35, vs + hv - 35
    along, side = us * d[0] + vs * d[1], -us * d[1] + vs * d[0]
    near = along > along.max() - 25
    width = np.percentile(side[near], 98) - np.percentile(side[near], 2)
    cap = along > along.max() - width * 0.8
    return float(us[cap].mean()), float(vs[cap].mean())


def on_plane(hand_eye: HandEye, uv, tcp, rpy) -> np.ndarray:
    """화면 광선과 z = TIP_Z 평면의 교점 [mm]."""
    a, b = (np.array(hand_eye.to_base(uv[0], uv[1], depth, tcp, rpy)) for depth in (300.0, 500.0))
    return a + (TIP_Z - a[2]) / (b[2] - a[2]) * (b - a)


def shift_of(reference: np.ndarray, current: np.ndarray, patch, pad: int) -> tuple:
    """reference 의 patch(x, y, w, h)가 current 에서 움직인 (du, dv)와 일치 점수."""
    x, y, w, h = (int(v) for v in patch)
    x0, y0 = max(0, x - pad), max(0, y - pad)
    window = current[y0:y + h + pad, x0:x + w + pad]
    result = cv2.matchTemplate(window, reference[y:y + h, x:x + w], cv2.TM_CCOEFF_NORMED)
    _, score, _, (px, py) = cv2.minMaxLoc(result)
    return px - (x - x0), py - (y - y0), score


def capture_d435(settings: VisionSettings) -> list:
    import rclpy
    from camera_stream import CameraStream
    rclpy.init()
    stream = CameraStream(settings)
    frames, last, seen, deadline = [], None, 0, time.time() + 60
    try:
        while len(frames) < D435_FRAMES:
            if time.time() > deadline:
                raise SystemExit("D435 영상이 안 옵니다. ROS_DOMAIN_ID 와 카메라 노드를 확인하세요")
            stream.spin_once(0.1)
            if stream.color is not None and stream.color is not last:
                last, seen = stream.color, seen + 1
                if seen > 6 and seen % 3 == 0:  # 이동 직후의 묵은 영상은 버린다
                    frames.append(last.copy())
        return frames
    finally:
        stream.destroy_node()
        rclpy.shutdown()


def measure(args) -> None:
    config = yaml.safe_load(CONFIG.read_text())
    settings = VisionSettings.from_env()
    tcp, rpy = TaughtPoses(settings.pose_file).tcp(VIEW_POSE)
    webcam = cv2.imread(config["frame_file"])
    if webcam is None or time.time() - Path(config["frame_file"]).stat().st_mtime > 3:
        raise SystemExit("웹캠 영상이 없거나 멈췄습니다. webcam_view.py 창을 켜세요")
    calib_path = (CONFIG.parent.parent / config["calibration_image"]).resolve()
    calib = cv2.imread(str(calib_path))
    if calib is None:
        raise SystemExit(f"웹캠 보정 기준 화면이 없습니다: {calib_path}")
    du, dv, score = shift_of(calib, webcam, WALL_PATCH, 20)
    if np.hypot(du, dv) > CAMERA_SHIFT_MAX_PX or score < 0.9:
        raise SystemExit(f"웹캠이 보정 때와 다른 자리입니다 ({du:+d}, {dv:+d} px, 일치 {score:.2f}). 화면 설정을 다시 맞추세요")

    if args.images:
        frames = [cv2.imread(f) for f in Path(args.images).read_text().split()]
    else:
        frames = capture_d435(settings)
    hand_eye = HandEye.load(settings.handeye_path, width=frames[0].shape[1])
    out = {"created_unix": int(time.time()), "skewers": {}}
    for number, (hint, direction) in D435_RODS.items():
        points = np.array([on_plane(hand_eye, find_end(f, hint, direction), tcp, rpy)[:2] for f in frames])
        spread = float(np.ptp(points, axis=0).max())
        if spread > D435_SPREAD_MAX_MM:
            raise SystemExit(f"{number}번: 측정이 {spread:.1f} mm 흔들립니다. 로봇이 멈췄는지 확인하세요")
        skewer = config["skewers"][number]
        xy = points.mean(axis=0)
        delta = xy - np.array(skewer["rod_ref"], float)
        if np.linalg.norm(delta) > MOVE_MAX_MM:
            raise SystemExit(f"{number}번 막대가 기준에서 {np.linalg.norm(delta):.1f} mm 옮겨졌습니다. 저장하지 않습니다")
        tip = np.array(skewer["tip"], float)
        u0, v0 = int(tip[0]) - 30, max(0, int(tip[1]) - 30)
        tu, tv, tip_score = shift_of(calib, webcam, (u0, v0, 60, 60), 80)
        j = np.array(skewer["jacobian"], float).reshape(2, 2)
        disagreement = float(np.linalg.norm(np.array([tu, tv]) - j @ delta))
        if tip_score < 0.8 or disagreement > AGREE_MAX_PX:
            raise SystemExit(f"{number}번: 손목 카메라와 웹캠이 맞지 않습니다 (차이 {disagreement:.0f} px, 일치 {tip_score:.2f}). "
                             "막대가 비어 있는지, 가려지지 않았는지 확인하세요")
        warn = "  ← 옮겨졌습니다. 주변을 확인하세요" if np.linalg.norm(delta) > MOVE_WARN_MM else ""
        print(f"{number}번: x {xy[0]:.1f} y {xy[1]:.1f} | 기준에서 {delta[0]:+.1f} {delta[1]:+.1f} mm, 웹캠 끝 이동 {tu:+d} {tv:+d} px{warn}")
        out["skewers"][number] = {"rod_xy": [round(float(v), 2) for v in xy],
                                  "delta_mm": [round(float(v), 2) for v in delta], "tip_shift_px": [int(tu), int(tv)]}

    reference = (CONFIG.parent.parent / config["reference_image"]).resolve()
    reference.parent.mkdir(parents=True, exist_ok=True)
    if not cv2.imwrite(str(reference), webcam):
        raise SystemExit("빈 막대 기준 화면을 저장하지 못했습니다")
    SESSION.write_text(yaml.safe_dump(out, sort_keys=False))
    print(f"저장: {SESSION} (공정이 끝나면 rod_session.py end)")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=["measure", "show", "end"])
    parser.add_argument("--images", help="measure: 카메라 대신 읽을 D435 컬러 사진 목록 파일")
    args = parser.parse_args()
    if args.command == "measure":
        SESSION.unlink(missing_ok=True)  # 재는 데 실패하면 예전 값이 남지 않게
        measure(args)
    elif args.command == "show":
        print(SESSION.read_text() if SESSION.exists() else "저장된 공정이 없습니다")
    else:
        SESSION.unlink(missing_ok=True)
        print("공정 종료: 꼬챙이 위치를 지웠습니다")


if __name__ == "__main__":
    sys.exit(main())
