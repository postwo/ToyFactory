#!/usr/bin/env python3
"""[임시] 팔을 scan_kitbox_r 로 옮긴다 (로봇이 움직인다!). 대시보드 머리줄의 임시 버튼이 실행기를 거쳐 부른다.

아무 자세에서나 가지 않는다. 벽·거치대에 걸리지 않는 것을 아는 아래 세 곳에서만 시작한다.
  - 이미 scan_kitbox_r: 아무것도 하지 않는다.
  - scan_workbox_r: 키팅이 늘 다니는 길로 scan_kitbox_r.
  - 작업박스 위에서 그리퍼가 수직인 자세 (집기가 중간에 멈춘 자리): 수직으로 z 250 까지 올라간 뒤 scan_workbox_r → scan_kitbox_r.
그 밖의 자세면 움직이지 않고 멈춘다.

  PYTHONNOUSERSITE=1 python3 kitting/goto_kitbox.py                    # 계획만
  PYTHONNOUSERSITE=1 python3 kitting/goto_kitbox.py --confirm-motion   # 실제로 움직인다
"""
from __future__ import annotations

import _thread
import argparse
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
VISION = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(VISION))
import arm  # noqa: E402
import estop as ES  # noqa: E402
import run_result as RR  # noqa: E402

WORK, KIT = "scan_workbox_r", "scan_kitbox_r"
AT_MM, AT_DEG = 5.0, 2.0
OVER_X, OVER_Y = (450.0, 850.0), (-200.0, 200.0)     # 작업박스 위로 보는 범위 [mm]
LIFT_Z = 250.0                                       # 키팅이 재료 위를 지나다니는 높이
VERTICAL_TOL_DEG = 2.0


def angle_diff(a: float, b: float) -> float:
    return abs((a - b + 180.0) % 360.0 - 180.0)


def near(xyz, rpy, pose) -> bool:
    return (all(abs(a - b) <= AT_MM for a, b in zip(xyz, pose[0]))
            and all(angle_diff(a, b) <= AT_DEG for a, b in zip(rpy, pose[1])))


def plan(xyz, rpy, work, kit) -> list[list[str]]:
    """지금 TCP 에서 갈 순서 (도구 인자 목록). 시작할 수 없는 자세면 arm.Stop."""
    if near(xyz, rpy, kit):
        return []
    goto_kit = ["pose_tool", "goto", KIT, "--auto-mode"]
    if near(xyz, rpy, work):
        return [goto_kit]
    vertical = angle_diff(rpy[0], 180.0) <= VERTICAL_TOL_DEG and angle_diff(rpy[1], 0.0) <= VERTICAL_TOL_DEG
    over = OVER_X[0] <= xyz[0] <= OVER_X[1] and OVER_Y[0] <= xyz[1] <= OVER_Y[1] and xyz[2] <= work[0][2] + AT_MM
    if not (vertical and over):
        raise arm.Stop(f"팔이 시작할 수 있는 자세가 아니라 움직이지 않습니다 (TCP x {xyz[0]:.0f}, y {xyz[1]:.0f}, z {xyz[2]:.0f}). "
                       f"{WORK} 로 먼저 옮긴 뒤 다시 하세요.", "ARM_NOT_AT_START")
    steps = []
    if xyz[2] < LIFT_Z:
        steps.append(["nudge_tool", "to", f"--ax={xyz[0]:.1f}", f"--ay={xyz[1]:.1f}", f"--az={LIFT_Z:.1f}",
                      f"--arx={rpy[0]:.2f}", f"--ary={rpy[1]:.2f}", f"--arz={rpy[2]:.2f}", "--min-z=0",
                      f"--max-travel={LIFT_Z - xyz[2] + 20:.0f}"])
    return steps + [["pose_tool", "goto", WORK, "--auto-mode"], goto_kit]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--confirm-motion", action="store_true", help="실제로 움직인다")
    a = ap.parse_args()
    os.environ.pop("FR5_POSE_FILE", None)   # 상대 경로면 TaughtPoses 가 깨진다 (run_kitting.py 와 같다)
    from settings import VisionSettings
    from taught_poses import TaughtPoses
    settings = VisionSettings.from_env()
    watch = None
    try:
        poses = TaughtPoses(settings.pose_file)
        xyz, rpy = arm.read_tcp()
        steps = plan(xyz, rpy, poses.tcp(WORK), poses.tcp(KIT))
        print(f"지금 TCP: x {xyz[0]:.1f}, y {xyz[1]:.1f}, z {xyz[2]:.1f}")
        for s in steps:
            print("  계획:", " ".join(s))
        if not steps:
            print(f"이미 {KIT} 에 있습니다.")
        if a.confirm_motion and steps:
            logdir = settings.results_dir / "kitting"
            logdir.mkdir(parents=True, exist_ok=True)
            motion = ES.MotionFile((logdir / "pause_goto").resolve())
            motion.prepare()
            os.environ["FR5_PAUSE_FILE"] = str(motion.path)
            os.environ["FR5_PAUSE_OWNER"] = str(os.getpid())

            def on_estop() -> None:
                motion.stop()
                print("\n[비상정지] 대시보드 비상정지 → 동작을 멈춥니다.", flush=True)
                _thread.interrupt_main()
            watch = ES.EstopWatch(on_estop)
            if not watch.start() or not watch.wait_first(3.0):
                print("[주의] 대시보드 비상정지를 받지 못합니다. 물리 비상정지 버튼만 쓸 수 있습니다.")
            if watch.triggered.is_set():
                raise arm.Stop("대시보드 비상정지가 걸려 있어 움직이지 않습니다.", "ESTOP_ACTIVE")
            for s in steps:
                arm.run_tool(s, f"{KIT} 로 이동", "goto_kitbox")
            print(f"{KIT} 에 도착했습니다.")
        RR.emit({"ok": True})
        return 0
    except KeyboardInterrupt:
        RR.emit({"ok": False, "code": "INTERRUPTED", "reason": f"{KIT} 로 이동을 중단했습니다"})
        return 130
    except arm.Stop as e:
        print(f"[멈춤] {e}")
        RR.emit(RR.failure(e))
        return 1
    finally:
        if watch is not None:
            watch.close()


if __name__ == "__main__":
    sys.exit(main())
