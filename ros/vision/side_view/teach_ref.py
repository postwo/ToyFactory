"""손으로 맞춘 자세에서 과일 기준을 만든다: 지금 구멍 위치를 저장하고, 수직으로 올라가며 높이별 위치와 이동 감도를 잰 뒤 돌아온다.

쓰는 법: 과일을 잡은 채 "이대로 수직으로 내리면 꽂힌다" 자세로 손맞춤 -> 자동 모드 -> 비상정지를 들고
  python3 side_view/teach_ref.py <과일> --skewer 2
손맞춤 전에 과일을 집어 막대 위 200 까지 가져다 놓으려면 (막대는 비우고, 그리퍼는 빈 채로):
  python3 side_view/teach_ref.py <과일> --skewer 2 --bring
결과: side_view/insert_ref/taught_rod<N>_<과일>.yaml (skewer_run 이 config.yaml 보다 우선해서 읽는다). 삽입은 하지 않는다.
"""
import argparse
import re
import time

import cv2
import numpy as np
import yaml

from skewer_run import HERE      # 먼저 import: webcam_check 가 쓰는 경로를 잡는다
from robot import HOLDING, Robot, RobotStop
from webcam_check import Webcam, find_fruit_hole, find_white_hole

HEIGHTS = (178.0, 180.0, 183.0, 186.0, 190.0, 200.0)
PER_MM_Z = np.array([-0.47, -2.65])      # 높이 1 mm 에 구멍이 움직이는 대략의 px (다음 위치 예상용)


def read_pose(robot) -> tuple:
    out = robot._tool("pose_tool", "show")
    out = getattr(out, "stdout", out)
    xyz = [float(v) for v in re.search(r"TCP 위치 \[mm\]: x (\S+?), y (\S+?), z (\S+)", out).groups()]
    rpy = [float(v) for v in re.search(r"TCP 자세 \[deg\]: rx (\S+?), ry (\S+?), rz (\S+)", out).groups()]
    return xyz, rpy


def bring(fruit: str, skewer: int, auto: bool) -> None:
    """시작 전 점검 -> 과일 집기 -> 막대 위 200 에서 멈춘다. 이어서 사람이 손맞춤한다."""
    import skewer_run as run_module
    run_module.AUTO = auto
    config = yaml.safe_load((HERE / "run.yaml").read_text(encoding="utf-8"))
    side = yaml.safe_load((HERE / "config.yaml").read_text(encoding="utf-8"))
    run = run_module.SkewerRun(config, side, skewer)
    run.fruit = fruit
    run_module.check_start_height(run.robot.check().xyz[2], config["start_min_z"])
    run.robot.ensure_gripper()
    if run.robot.gripper()[0] == HOLDING:
        raise RobotStop("그리퍼에 물건이 있습니다. 비우고 시작하세요")
    run_module.preflight(run, [(skewer, [fruit])])
    run.pick_fruit(fruit)
    ref = run.photo.get(fruit) or run.photo[config["insert"]["default_photo"]]
    (x, y), rpy = ref["xy"], ref["rpy"]
    travel, speed = config["insert"]["travel_z"], config["speed"]
    if run.target.get("via_xy"):
        run.robot.move(*run.target["via_xy"], travel, rpy, speed["travel"])
    run.robot.move(x, y, travel, rpy, speed["travel"])
    run.robot.move(x, y, config["insert"]["measure_z"], rpy, speed["approach"])
    print(f"{skewer}번 막대 위 200 에서 멈췄습니다. 수동 모드로 손맞춤(z 172~185) -> 자동 모드 -> --bring 없이 다시 실행하세요")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("fruit")
    parser.add_argument("--skewer", type=int, default=1, choices=(1, 2))
    parser.add_argument("--white", action="store_true", help="흰 과일(용과)")
    parser.add_argument("--bring", action="store_true", help="과일을 집어 막대 위 200 까지만 가져다 놓는다 (손맞춤 준비)")
    parser.add_argument("--auto", action="store_true", help="--bring 에서 Enter 확인 없이 진행")
    args = parser.parse_args()
    if args.bring:
        bring(args.fruit, args.skewer, args.auto)
        return
    robot, cam = Robot(), Webcam()
    side = yaml.safe_load((HERE / "config.yaml").read_text(encoding="utf-8"))
    rod = side["marks"]["rods"][args.skewer]
    known = sorted(side["skewer_fruit" if args.skewer == 1 else f"skewer_fruit_rod{args.skewer}"]["strawberry"]["path"])   # 다음 위치 예상용
    run_cfg = yaml.safe_load((HERE / "run.yaml").read_text(encoding="utf-8"))
    patch = run_cfg["insert"]["rod_patch"] if args.skewer == 1 else side["skewer_target"][args.skewer]["rod_patch"]
    cam.tip, cam.low = tuple(rod["tip"]), tuple(rod["low"])
    robot.check()
    if robot.gripper()[0] != HOLDING:
        raise RobotStop("과일을 잡고 있지 않습니다")
    (x, y, z0), rpy = read_pose(robot)
    if not 172.0 <= z0 <= 185.0:
        raise RobotStop(f"손맞춤 높이(z {z0})가 172~185 밖입니다")

    def hole(near):
        found = []
        for _ in range(9):
            frame = cam.frame()
            got = find_white_hole(frame, near) if args.white else find_fruit_hole(frame, cam.tip, cam.low, near=near, near_px=25 if near is not None else 50)
            if got:
                found.append(got)
        return np.median(np.array(found), axis=0) if len(found) > 4 else None

    def expected(z):
        zs = [p[0] for p in known]
        return np.array([np.interp(z, zs, [p[1] for p in known]), np.interp(z, zs, [p[2] for p in known])])

    # 막대가 이미 구멍에 들어간 자세면 여기서는 안 보인다. 수직으로 올라가며 보이는 높이부터 기록한다
    first = hole(expected(z0))
    cv2.imwrite(str(HERE / "insert_ref" / f"taught_rod{args.skewer}_{args.fruit}.jpg"), cam.frame())
    path = [] if first is None else [[round(z0, 2), round(float(first[0]), 1), round(float(first[1]), 1)]]
    offset = np.zeros(2) if first is None else first - expected(z0)
    for z in (h for h in HEIGHTS if h > z0 + 0.5):
        robot.check_holding()
        robot.move(x, y, z, rpy, 10)
        time.sleep(1.2)
        got = hole(expected(z) + offset)
        print(f"  {z}: 구멍 {None if got is None else np.round(got, 1)}")
        if got is not None:
            offset = got - expected(z)
            path.append([z, round(float(got[0]), 1), round(float(got[1]), 1)])
    if not path:
        raise RobotStop("어느 높이에서도 구멍을 못 찾았습니다")
    if path[-1][0] != 200.0:
        raise RobotStop("200 에서 구멍을 못 찾아 감도를 잴 수 없습니다")
    top, columns = np.array(path[-1][1:]), []
    for dx, dy in ((3.0, 0.0), (0.0, -3.0)):
        robot.move(x + dx, y + dy, 200.0, rpy, 10)
        time.sleep(1.2)
        got = hole(top + (np.array([-0.3, 7.5]) if dx else np.array([10.0, 1.0])))
        if got is None:
            raise RobotStop("감도 측정에서 구멍을 못 찾았습니다")
        columns.append((got - top) / (dx + dy))
    robot.move(x, y, 200.0, rpy, 10)
    time.sleep(1.2)
    empty = cam.frame()
    for z in [h for h in (190.0, 183.0, 178.0) if h > z0 + 0.5] + [round(z0, 2)]:    # 손맞춤 자리로 되돌아간다
        robot.move(x, y, z, rpy, 10)
        time.sleep(1.2)
        du, dv, score = cam.rod_push(empty, cam.frame(), patch)
        print(f"  내려오며 {z}: 막대 ({du:+d}, {dv:+d}) 일치 {score:.2f}")
        if max(abs(du), abs(dv)) > 4 and score >= 0.85:
            robot.move(x, y, 184.0, rpy, 10)
            raise RobotStop("내려오다 막대가 밀렸습니다. 184 로 올렸습니다")
    ref = {"grip_percent": robot.gripper()[1], "xy": [round(x, 2), round(y, 2)], "rpy": [round(v, 3) for v in rpy], "path": path,
           "px_per_mm": np.round(np.column_stack(columns), 2).tolist(), "tol_px": 3.0}
    if args.white:
        ref["white"] = True
    target = HERE / "insert_ref" / f"taught_rod{args.skewer}_{args.fruit}.yaml"
    target.write_text(yaml.safe_dump(ref, sort_keys=False), encoding="utf-8")
    print(f"저장 {target}")


if __name__ == "__main__":
    main()
