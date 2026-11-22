#!/usr/bin/env python3
"""움직임으로 카메라 보정 자료 모으기: 팔을 스캔 자세 주변 여러 자리로 옮기며 과일 위치를 기록한다.

과일은 안 움직이므로, 팔이 움직인 만큼 화면의 과일이 어떻게 움직이는지가 카메라 방향·배율을 알려 준다.
자세 이동은 C++ nudge_tool 이 하고, 이 스크립트는 그 도구를 호출하고 사진·TCP 를 기록한다.

실행 (카메라 노드가 켜져 있고, 팔이 기준 자세 근처에 있어야 함. 팔이 움직인다!):
  PYTHONNOUSERSITE=1 python3 calib_motion.py scan_top --confirm-motion
기준 자세(scan_top)로 먼저 goto 한 뒤 실행한다. 끝나면 기준 자세로 돌아온다.
결과: results/calib_<이름>.json
"""
import json
import re
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import rclpy
from sensor_msgs.msg import CameraInfo

from camera_stream import CameraStream
from detect_fruits import detect
from settings import VisionSettings

MANIPULATOR = Path(__file__).resolve().parent.parent / "manipulator"
POSE_TOOL = MANIPULATOR / "build" / "pose_tool"
NUDGE_TOOL = MANIPULATOR / "build" / "nudge_tool"
STEP_MM = 20
VEL = "20"
# 기준 자세에서 (dx, dy, dz) [mm]. 이웃 점끼리 40mm 이하로 이어지는 순서.
PATH = [(0, 0, 0), (40, 0, 0), (40, 40, 0), (0, 40, 0), (-40, 40, 0), (-40, 0, 0), (-40, -40, 0),
        (0, -40, 0), (40, -40, 0), (0, 0, 0), (0, 0, -30), (0, 0, 30), (0, 0, 0)]


def read_tcp() -> dict:
    out = subprocess.run([str(POSE_TOOL), "show"], cwd=MANIPULATOR, capture_output=True, text=True, timeout=20).stdout
    xyz = re.search(r"x (-?[\d.]+), y (-?[\d.]+), z (-?[\d.]+)", out)
    rpy = re.search(r"rx (-?[\d.]+), ry (-?[\d.]+), rz (-?[\d.]+)", out)
    if not xyz or not rpy:
        raise RuntimeError("TCP 를 읽지 못했습니다:\n" + out)
    return {"xyz": [float(v) for v in xyz.groups()], "rpy": [float(v) for v in rpy.groups()]}


def nudge(anchor: str, d) -> None:
    cmd = [str(NUDGE_TOOL), "move", f"--dx={d[0]}", f"--dy={d[1]}", f"--dz={d[2]}", f"--vel={VEL}",
           f"--anchor={anchor}", "--box-x=60", "--box-y=60", "--box-z=45", "--confirm-motion"]
    result = subprocess.run(cmd, cwd=MANIPULATOR, capture_output=True, text=True, timeout=60)
    if result.returncode != 0:
        raise RuntimeError("nudge_tool 실패:\n" + result.stdout + result.stderr)


def move_by(anchor: str, delta) -> None:
    n = int(np.ceil(max(abs(v) for v in delta) / STEP_MM)) if any(delta) else 0
    for _ in range(n):
        nudge(anchor, [round(v / n, 3) for v in delta])


def get_intrinsics(stream: CameraStream) -> dict:
    holder = {}
    stream.create_subscription(CameraInfo, "/camera/camera/color/camera_info", lambda m: holder.update(k=list(m.k)), 1)
    t0 = time.time()
    while "k" not in holder and time.time() - t0 < 10:
        stream.spin_once(0.2)
    if "k" not in holder:
        raise RuntimeError("camera_info 를 받지 못했습니다.")
    k = holder["k"]
    return {"fx": k[0], "fy": k[4], "cx": k[2], "cy": k[5]}


def observe(stream: CameraStream) -> dict:
    time.sleep(1.0)  # 움직임이 가라앉고 노출이 안정되도록
    for _ in range(12):
        stream.spin_once(0.1)
    found = detect(stream.color, stream.depth)
    return {k: {"u": b.cx, "v": b.cy, "depth_mm": b.depth_mm, "area": b.area} for k, b in found.items()}


def main():
    anchor = sys.argv[1] if len(sys.argv) > 1 else "scan_top"
    if "--confirm-motion" not in sys.argv:
        raise SystemExit("팔이 움직입니다. 주변을 확인하고 --confirm-motion 을 붙여 다시 실행하세요.")
    settings = VisionSettings.from_env()
    settings.results_dir.mkdir(parents=True, exist_ok=True)
    rclpy.init()
    stream = CameraStream(settings)
    samples, at = [], (0, 0, 0)
    try:
        while not stream.has_frames():
            stream.spin_once(0.2)
        intr = get_intrinsics(stream)
        for target in PATH:
            move_by(anchor, [t - a for t, a in zip(target, at)])
            at = target
            tcp = read_tcp()
            obs = observe(stream)
            samples.append({"offset": list(target), "tcp": tcp, "fruits": obs})
            print(f"offset {target}  TCP {tcp['xyz']}  과일 {sorted(obs)}", flush=True)
    finally:
        out = settings.results_dir / f"calib_{anchor}.json"
        out.write_text(json.dumps({"anchor": anchor, "intrinsics": intr if "intr" in dir() else None, "samples": samples}, indent=1))
        print(f"저장: {out}")
        stream.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()
