#!/usr/bin/env python3
"""팔을 scan_workbox_r 또는 scan_kitbox_r 로 옮긴다 (로봇이 움직인다!). 대시보드 머리줄의 버튼이 실행기를 거쳐 --to kitbox 로 부른다.
(2026-12-04: 목적지를 scan_kitbox_r 에서 scan_workbox_r 로 바꿨다. 파일·명령 이름 GOTO_KITBOX 는 그대로 둔다.)

아무 자세에서나 가지 않는다. 벽·거치대에 걸리지 않는 것을 아는 아래 곳에서만 시작한다.
  - 이미 scan_workbox_r: 아무것도 하지 않는다.
  - scan_kitbox_r: 키팅이 늘 다니는 길로 scan_workbox_r.
  - 작업박스 위에서 그리퍼가 수직인 자세 (집기가 중간에 멈춘 자리): 수직으로 z 250 까지 올라간 뒤 scan_workbox_r.
  - 작업박스 위 z 250 이상에서 기울기가 scan_workbox_r 이하인 자세 (scan_workbox_r 로 가다 멈춘 자리): 바로 scan_workbox_r.
위에 없으면 other_route 가 키팅의 복귀 길(카드 자세 위, 조립 쪽 가르친 자세 근처, 칸 위, 벽 경유 이동 중, 앞쪽의 거의 수직인 자리)을
찾는다. 그것도 없으면 움직이지 않고 멈춘다.
--to kitbox 는 이미 scan_kitbox_r 이면 아무것도 하지 않고, 아니면 위의 길로 scan_workbox_r 에 간 뒤 키팅이 다니는 길로
scan_kitbox_r 에 간다.

  PYTHONNOUSERSITE=1 python3 kitting/goto_kitbox.py                    # 계획만
  PYTHONNOUSERSITE=1 python3 kitting/goto_kitbox.py --confirm-motion   # 실제로 움직인다
  PYTHONNOUSERSITE=1 python3 kitting/goto_kitbox.py --to kitbox --confirm-motion   # scan_kitbox_r 로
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
OVER_X, OVER_Y = (450.0, 850.0), (-250.0, 250.0)     # 작업박스 위로 보는 범위 [mm]
LIFT_Z = 250.0                                       # 키팅이 재료 위를 지나다니는 높이
VERTICAL_TOL_DEG = 2.0


def angle_diff(a: float, b: float) -> float:
    return abs((a - b + 180.0) % 360.0 - 180.0)


def near(xyz, rpy, pose) -> bool:
    return (all(abs(a - b) <= AT_MM for a, b in zip(xyz, pose[0]))
            and all(angle_diff(a, b) <= AT_DEG for a, b in zip(rpy, pose[1])))


def plan(xyz, rpy, work, kit) -> list[list[str]]:
    """지금 TCP 에서 갈 순서 (도구 인자 목록). 시작할 수 없는 자세면 arm.Stop."""
    if near(xyz, rpy, work):
        return []
    goto_work = ["pose_tool", "goto", WORK, "--auto-mode"]
    if near(xyz, rpy, kit):
        return [goto_work]
    over = OVER_X[0] <= xyz[0] <= OVER_X[1] and OVER_Y[0] <= xyz[1] <= OVER_Y[1] and xyz[2] <= work[0][2] + AT_MM
    tilt = (angle_diff(rpy[0], 180.0), angle_diff(rpy[1], 0.0))
    if over and all(t <= VERTICAL_TOL_DEG for t in tilt):
        if xyz[2] >= LIFT_Z:
            return [goto_work]
        lift = ["nudge_tool", "to", f"--ax={xyz[0]:.1f}", f"--ay={xyz[1]:.1f}", f"--az={LIFT_Z:.1f}",
                f"--arx={rpy[0]:.2f}", f"--ary={rpy[1]:.2f}", f"--arz={rpy[2]:.2f}", "--min-z=0",
                f"--max-travel={LIFT_Z - xyz[2] + 20:.0f}"]
        return [lift, goto_work]
    most = (angle_diff(work[1][0], 180.0), angle_diff(work[1][1], 0.0))
    if over and xyz[2] >= LIFT_Z and all(t <= m + VERTICAL_TOL_DEG for t, m in zip(tilt, most)):
        return [goto_work]
    raise arm.Stop(f"팔이 시작할 수 있는 자세가 아니라 움직이지 않습니다 (TCP x {xyz[0]:.0f}, y {xyz[1]:.0f}, z {xyz[2]:.0f}). "
                   "티치 펜던트로 작업박스 위로 옮긴 뒤 다시 하세요.", "ARM_NOT_AT_START")


def plan_to_kit(xyz, rpy, work, kit) -> list[list[str]]:
    """scan_kitbox_r 로 가는 순서. scan_workbox_r 를 거치며, 시작할 수 있는 자세는 plan 과 같다."""
    if near(xyz, rpy, kit):
        return []
    return [*plan(xyz, rpy, work, kit), ["pose_tool", "goto", KIT, "--auto-mode"]]


def other_route(xyz, rpy, target: str, poses) -> list[list[str]] | None:
    """plan 이 모르는 자리에서 키팅의 복귀 길(run_kitting)로 target 까지. 카드 자세 위, 조립 쪽, 칸 위, 벽 경유 중, 앞쪽의 거의 수직인 자리.
    아는 길이 없으면 None."""
    import run_kitting as R
    joints = R.P.read_joints()
    card_xyz, card_rpy = R.card_tcp()
    goto = lambda name: ["pose_tool", "goto", name, "--auto-mode"]
    if R.card_area(xyz, rpy, card_xyz, card_rpy):
        up = ["nudge_tool", "to", f"--ax={card_xyz[0]:.1f}", f"--ay={card_xyz[1]:.1f}", f"--az={R.CARD_ABOVE_Z:.1f}",
              f"--arx={card_rpy[0]:.2f}", f"--ary={card_rpy[1]:.2f}", f"--arz={card_rpy[2]:.2f}", "--min-z=0", "--max-travel=300"]
        route = [up, goto(WORK)]
    elif R.assembly_side_pose(joints, poses):
        active, percent = R.gripper_info()
        if active and percent < R.GRIPPER_OPEN_MIN:
            raise arm.Stop(f"조립 쪽에서 과일을 잡고 있어 움직이지 않습니다 ({percent} %). 과일을 빼고 그리퍼를 연 뒤 다시 누르세요.", "RECOVER_HOLDING")
        route = [goto(name) for name in R.WALL_ROUTE]
    elif R.on_transit(joints, poses.joints(WORK), poses.joints(KIT)):
        route = [goto(WORK)]
    else:
        route = R.known_route(joints, xyz, rpy, poses, R.kit_slots(), R.reachable_pose)
    if route and route[-1][2] != target:
        route = [*route, goto(target)]
    return route


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--confirm-motion", action="store_true", help="실제로 움직인다")
    ap.add_argument("--to", choices=("workbox", "kitbox"), default="workbox", help="목적지 (기본 workbox)")
    a = ap.parse_args()
    target, planner = (KIT, plan_to_kit) if a.to == "kitbox" else (WORK, plan)
    os.environ.pop("FR5_POSE_FILE", None)   # 상대 경로면 TaughtPoses 가 깨진다 (run_kitting.py 와 같다)
    from settings import VisionSettings
    from taught_poses import TaughtPoses
    settings = VisionSettings.from_env()
    watch = None
    try:
        poses = TaughtPoses(settings.pose_file)
        xyz, rpy = arm.read_tcp()
        try:
            steps = planner(xyz, rpy, poses.tcp(WORK), poses.tcp(KIT))
        except arm.Stop as unknown:
            steps = other_route(xyz, rpy, target, poses)
            if steps is None:
                raise unknown
        print(f"지금 TCP: x {xyz[0]:.1f}, y {xyz[1]:.1f}, z {xyz[2]:.1f}")
        for s in steps:
            print("  계획:", " ".join(s))
        if not steps:
            print(f"이미 {target} 에 있습니다.")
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
                arm.run_tool(s, f"{target} 로 이동", "goto_kitbox")
            print(f"{target} 에 도착했습니다.")
        RR.emit({"ok": True})
        return 0
    except KeyboardInterrupt:
        RR.emit({"ok": False, "code": "INTERRUPTED", "reason": f"{target} 로 이동을 중단했습니다"})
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
