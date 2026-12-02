#!/usr/bin/env python3
"""LIMO 키트박스의 과일 하나를 집어 1번 꼬챙이에 꽂는다 (옆보기 웹캠 배치).

순서: (막대는 고정 좌표) -> scan_limo 에서 과일 찾기 -> 집기 -> 1번 위로 직행 -> 웹캠으로 y 맞춤
      -> 178 까지 한 번에 내려가 세밀 조정(키 입력) -> 단계 하강(막대 밀림 감시) -> 확인 후 놓기

  source /opt/ros/humble/setup.bash
  FR5_WEBCAM_MARKS=side python3 ../webcam_view.py        # 다른 터미널에서 켜 둔다
  python3 skewer_run.py strawberry                       # 단계마다 Enter 로 확인
  python3 skewer_run.py strawberry --measure-rod         # 막대를 옮겼을 때: D435 로 다시 잰다
  python3 skewer_run.py strawberry --no-notify           # 대시보드 /state_event 알림 끄기 (기본은 보낸다: SKEWERING, ITEM_SKEWERED, 멈추면 RUN_STOPPED)

로봇은 자동 모드여야 한다. Ctrl+C 는 다음 명령을 막을 뿐 움직이는 팔은 못 멈춘다: 비상 정지를 쓴다.
이상(고장, 파지 풀림, 막대 밀림)이 있으면 그 자리에서 멈추고 그리퍼를 열지 않는다.
"""
import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import yaml

HERE = Path(__file__).resolve().parent
VISION = HERE.parent
sys.path.insert(0, str(VISION))
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(VISION / "kitting"))
os.environ.setdefault("ROS_DOMAIN_ID", "87")
os.environ.setdefault("ROS_LOCALHOST_ONLY", "0")
os.environ.setdefault("FR5_COMPRESSED", "1")

from handeye import HandEye  # noqa: E402
from settings import VisionSettings  # noqa: E402
from taught_poses import TaughtPoses  # noqa: E402

import rods  # noqa: E402
import state_event as SE  # noqa: E402  (대시보드 /state_event, 키팅과 같은 길)
from robot import HOLDING, Robot, RobotStop  # noqa: E402
from webcam_check import Webcam  # noqa: E402

YOLO_PYTHON = Path.home() / "venvs/yolo/bin/python"
KEYS = {"a": (0.0, -1.0), "d": (0.0, 1.0), "w": (1.0, 0.0), "s": (-1.0, 0.0)}


def check_start_height(z: float, minimum: float) -> None:
    """낮은 곳(막대 둘레, 박스 안)에서 시작하면 첫 이동에서 걸린다."""
    if z < minimum:
        raise RobotStop(f"팔이 낮습니다 (z {z:.0f}). 수직으로 z {minimum:.0f} 이상 올린 뒤 다시 실행하세요")


def pick_target(hole_xy, pick: dict):
    """카메라 구멍 좌표 -> (집는 x, y, 손목 자세). 맨 오른쪽 칸은 손목을 반대로 한다."""
    side = pick["flipped"] if hole_xy[1] < pick["flipped_if_y_below"] else pick["normal"]
    return hole_xy[0] + side["offset"][0], hole_xy[1] + side["offset"][1], side["rpy"]


def y_correction(du_px: float, insert: dict) -> float:
    """구멍 - 막대선이 du_px 일 때 옮길 로봇 y [mm]. 맞은 상태의 값(du_target_px)에서 허용 범위 안이면 0."""
    error = du_px - insert["du_target_px"]
    if abs(error) <= insert["du_ok_px"]:
        return 0.0
    return -error / insert["du_per_mm_y"]


def grasp_height(name: str, pick: dict) -> float:
    """과일별 예외가 있으면 그 높이, 없으면 기본 높이."""
    return pick.get("grasp_z_by_fruit", {}).get(name, pick["grasp_z"])


AUTO = False    # --auto: 사람이 Enter 를 누르지 않고 이어 간다 (키팅 연결 실행). [주의] 질문은 계속하지 않고 멈춘다


def ask(message: str) -> str:
    if AUTO:
        print(f"  [자동] {message}")
        return ""
    try:
        return input(f"{message} (Enter 진행, q 중단): ").strip().lower()
    except EOFError:
        return "q"


def confirm(message: str) -> None:
    if AUTO and message.startswith("[주의]"):
        raise RobotStop(message)
    if ask(message) == "q":
        raise RobotStop("사용자가 중단했습니다")


def capture_d435() -> np.ndarray:
    from camera_stream import CameraStream
    import rclpy
    rclpy.init()
    stream = CameraStream(VisionSettings.from_env())
    try:
        start = time.time()
        while time.time() - start < 3 or stream.color is None:   # 이동 직후의 묵은 영상은 버린다
            stream.spin_once(0.1)
            if time.time() - start > 30:
                raise RobotStop("D435 영상이 안 옵니다")
        # 막대 측정(HandEye width=1280, rods.py)은 1280x720 좌표를 쓴다. 카메라가 1920x1080 으로 켜져 있으면 막대를 못 찾는다.
        import cv2
        return cv2.resize(stream.color, (1280, 720), interpolation=cv2.INTER_AREA)
    finally:
        stream.destroy_node()
        rclpy.shutdown()


def detect_fruit(name: str) -> dict:
    """팔이 scan_limo 에 있을 때 YOLO 로 과일을 찾는다."""
    done = subprocess.run([str(YOLO_PYTHON), "locate_yolo.py", "--pose", "scan_limo", "--once"], cwd=VISION,
                          capture_output=True, text=True, timeout=120)
    saved = [line.split()[-1] for line in done.stdout.splitlines() if line.startswith("저장 ")]
    if done.returncode != 0 or not saved:
        raise RobotStop("과일 인식 실패:\n" + done.stdout[-800:] + done.stderr[-800:])
    detections = json.loads(Path(saved[-1]).read_text())
    return by_slot_label(name, label_slots(saved[-1]), detections)


def label_slots(detections_path: str) -> list:
    """키트박스 화면(한글 라벨)과 같은 칸별 색 판정. 같은 순간의 영상(_color.png)을 쓴다."""
    import cv2
    import kitbox_view
    color = cv2.imread(detections_path.replace("_yolo.json", "_color.png"))
    if color is None:
        raise RobotStop("과일 인식 영상이 없습니다")
    entries, _, note = kitbox_view.analyze_kitbox(color, tcp=TaughtPoses(VisionSettings.from_env().pose_file).tcp("scan_limo"))
    if note:
        raise RobotStop(f"키트박스 칸을 못 찾았습니다: {note}")
    return entries


def by_slot_label(name: str, slots: list, detections: list, near_mm: float = 20.0) -> dict:
    """이름은 칸 색 판정으로 정하고(YOLO 가 포도를 블루베리로 읽는다), 구멍 좌표는 그 칸 자리의 검출에서 가져온다."""
    mine = [s for s in slots if s["fruit"] == name and s["status"] == "ok"]
    if not mine:    # 칸 맞춤이 한 칸 밀리면 끝 칸이 빠진다: 어느 칸에도 안 걸리는 확실한 YOLO 검출 하나는 받는다
        outside = [r for r in detections if r["fruit"] == name and r["hole_xyz"] is not None and (r.get("yolo_conf") or 0.0) >= 0.85
                   and all(np.hypot(r["hole_xyz"][0] - s["x"], r["hole_xyz"][1] - s["y"]) > near_mm for s in slots)]
        if len(outside) == 1:
            return outside[0]
    if len(mine) != 1:
        raise RobotStop(f"{name} 칸을 하나로 정하지 못했습니다 ({len(mine)}곳)")
    here = [r for r in detections if r["hole_xyz"] is not None
            and np.hypot(r["hole_xyz"][0] - mine[0]["x"], r["hole_xyz"][1] - mine[0]["y"]) <= near_mm]
    if not here:
        raise RobotStop(f"{name} 칸({mine[0]['slot']}번)에서 구멍이 안 보입니다")
    return max(here, key=lambda r: r.get("yolo_conf") or 0.0)


class SkewerRun:
    fruit = ""
    def __init__(self, config: dict, side_config: dict) -> None:
        self.c = config
        self.pick, self.insert, self.speed = config["pick"], config["insert"], config["speed"]
        self.target = side_config["skewer_target"][1]
        self.robot = Robot()
        self.webcam = Webcam()
        self.settings = VisionSettings.from_env()
        self.poses = TaughtPoses(self.settings.pose_file)
        self.fruit = ""

    # 1. 막대 좌표 (빈손)
    def measure_rod(self) -> np.ndarray:
        if self.robot.gripper()[0] == 2:
            raise RobotStop("그리퍼에 물건이 있습니다. 막대 측정은 빈손으로 합니다")
        confirm(f"1번 막대를 재러 {self.c['rod_view_pose']} 로 갑니다")
        self.robot.goto(self.c["rod_view_pose"], self.speed["travel"])
        xyz, rpy = self.poses.tcp(self.c["rod_view_pose"])
        expected = [*self.target["d435_tip_xy"], 177.0]
        hand_eye = HandEye.load(self.settings.handeye_path, width=1280)
        tip = rods.measure_tip(hand_eye, [*xyz, *rpy], self.c["rod_view_offsets"], expected,
                               lambda tcp: self.robot.move(*tcp[:3], tcp[3:], self.speed["travel"]),
                               capture_d435, self.c["rod_gap_max_mm"])
        moved = float(np.linalg.norm(tip[:2] - self.target["d435_tip_xy"]))
        print(f"  막대 끝 x {tip[0]:.1f} y {tip[1]:.1f} z {tip[2]:.1f} (기준에서 {moved:.1f} mm)")
        if moved > self.c["rod_move_max_mm"]:
            raise RobotStop("막대가 기준에서 너무 멀리 있습니다")
        return tip[:2] + np.array(self.target["hand_offset_xy"])

    # 2~3. 과일 확인과 집기
    def pick_fruit(self, name: str) -> None:
        confirm(f"{self.c['scan_pose']} 로 가서 {name} 을(를) 찾습니다")
        self.robot.goto(self.c["scan_pose"], self.speed["travel"])
        found = detect_fruit(name)
        hole, top = found["hole_xyz"], found["xyz"]
        if np.hypot(hole[0] - top[0], hole[1] - top[1]) > self.pick["hole_top_max_mm"] + 5.0:
            confirm(f"[주의] 구멍 좌표 {hole[:2]} 가 윗면 {top[:2]} 에서 멉니다. 잘못 잡았을 수 있습니다")
        x, y, rpy = pick_target(hole, self.pick)
        self.robot.grip(100)
        self.robot.move(x, y, self.pick["hover_z"] + 60, rpy, self.speed["travel"])
        self.robot.move(x, y, self.pick["hover_z"], rpy, self.speed["approach"])
        confirm("손가락 가운데에 과일이 오는지 눈으로 확인하세요")
        self.robot.move(x, y, grasp_height(name, self.pick), rpy, self.speed["approach"])
        self.robot.check()
        self.robot.grip(self.pick["gripper_close"], self.pick["gripper_force"])
        time.sleep(self.pick["settle_s"])
        print(f"  잡음 {self.robot.check_holding()}%")
        for px, py, z in lift_path(x, y, self.pick):
            self.robot.move(px, py, z, rpy, self.speed["approach"])
            time.sleep(self.pick["settle_s"])
            self.robot.check_holding()

    # 4. 꼬챙이 위, 웹캠 보정, 삽입
    def _monitor(self, reference: np.ndarray) -> None:
        du, dv, score = self.webcam.rod_push(reference, self.webcam.frame(), self.insert["rod_patch"])
        print(f"  막대 밀림 ({du:+d}, {dv:+d}) px, 일치 {score:.2f}")
        limit = self.insert["rod_push_max_px"]
        if abs(du) > limit or abs(dv) > limit or score < self.insert["rod_score_min"]:
            raise RobotStop("막대가 밀렸거나 가려졌습니다")

    def _descend(self, x, y, z, reference) -> None:
        self.robot.check_holding()
        self.robot.move(x, y, z, self.target["rpy"], self.speed["approach"])
        time.sleep(1.0)
        self._monitor(reference)

    def _shift(self, x, y, new_x, new_y, reference) -> None:
        """막대 가까이에서는 올라간 뒤에 옆으로 옮기고 다시 내려온다."""
        z_up, z_fine, rpy = self.insert["lift_to_shift_z"], self.insert["fine_z"], self.target["rpy"]
        self.robot.move(x, y, z_up, rpy, self.speed["approach"])
        self.robot.move(new_x, new_y, z_up, rpy, self.speed["approach"])
        self._descend(new_x, new_y, z_fine, reference)

    def _compare_good_view(self) -> None:
        """지금 구멍 위치가 '들어가는 모습'에서 얼마나 다른지 알려 준다 (참고용, 자동으로 옮기지 않는다)."""
        good, offset = self.target.get("good_view"), self.webcam.hole_offset()
        if not good or offset is None:
            print("  정답 화면과 비교할 수 없습니다 (구멍을 못 찾음). 눈으로 확인하세요")
            return
        du, dv = offset[0] - good["du_px"], offset[2] - self.webcam.tip[1] - good["dv_px"]
        print(f"  정답 화면과 차이: 좌우 {du:+.0f} px, 상하 {dv:+.0f} px (약 3 px = 1 mm)")

    def insert_fruit(self, xy) -> None:
        rpy, start = self.target["rpy"], np.array(xy, float)
        x, y = float(start[0]), float(start[1])
        confirm(f"1번 위 ({x:.1f}, {y:.1f}) 로 바로 갑니다")
        # 집어 올린 자리에서 곧장 간다 (12-01 사용자 지시: scan_limo 를 거치지 않는다)
        self.robot.move(x, y, self.insert["travel_z"], rpy, self.speed["travel"])
        time.sleep(1.0)
        reference = self.webcam.frame()   # 1번 위에서 찍는다. 다른 자세에서는 팔과 케이블이 막대를 가린다
        self.robot.move(x, y, self.insert["measure_z"], rpy, self.speed["approach"])
        self._monitor(reference)

        offset = self.webcam.hole_offset()
        if offset is None:
            confirm("[주의] 웹캠에서 밑구멍을 못 찾았습니다. 보정 없이 진행합니다")
        else:
            dy = y_correction(offset[0], self.insert)
            print(f"  밑구멍 ({offset[1]:.0f}, {offset[2]:.0f}), 막대선에서 {offset[0]:+.1f} px -> y {dy:+.1f} mm")
            if abs(dy) > self.insert["shift_max_mm"]:
                raise RobotStop("웹캠 보정량이 한도를 넘습니다")
            if dy:
                y += dy
                self.robot.move(x, y, self.insert["measure_z"], rpy, self.speed["approach"])

        confirm(f"{self.insert['fine_z']} 까지 한 번에 내려갑니다. 비상 정지 가까이에서 지켜보세요")
        self._descend(x, y, self.insert["fine_z"], reference)
        if AUTO:   # 구멍이 맞는지 자동으로 확인할 방법이 없다 (12-03 파인애플: 안 맞은 채 내려감). 사람이 볼 때까지 잡은 채 멈춘다
            raise RobotStop(f"{self.insert['fine_z']} 에서 멈춤: 구멍이 꼬챙이에 맞는지 눈으로 확인하세요 (과일은 잡고 있음)")
        while True:
            self._compare_good_view()
            key = ask("세밀 조정: a/d = y -/+1mm, w/s = x +/-1mm, ok = 이대로 내려가기")
            if key == "q":
                raise RobotStop("사용자가 중단했습니다")
            if key in ("", "ok"):
                break
            if key not in KEYS:
                continue
            new_x, new_y = x + KEYS[key][0], y + KEYS[key][1]
            if np.hypot(new_x - start[0], new_y - start[1]) > self.insert["shift_max_mm"]:
                print("  보정 한도를 넘어 옮기지 않습니다")
                continue
            self._shift(x, y, new_x, new_y, reference)
            x, y = new_x, new_y

        for z in self.insert["steps_z"]:
            self._descend(x, y, z, reference)
        self.robot.check_holding()
        confirm(f"z {self.target['release_z']} 입니다. 파지를 풉니다")
        self.robot.grip(100)
        time.sleep(2.0)
        SE.emit("ITEM_SKEWERED", fruit=self.fruit)     # 대시보드: 1번 꼬챙이에 꽂음
        print(f"  놓음. TCP ({x:.1f}, {y:.1f}), 손 맞춤과 비교하려면 이 값을 기록하세요")
        confirm("수직으로 올라가 scan 자세로 돌아갑니다")
        self.robot.move(x, y, self.insert["travel_z"], rpy, self.speed["approach"])
        self.robot.goto(self.c["scan_pose"], self.speed["travel"])

    def skewer_all(self, fruits: list, xy) -> None:
        """과일을 카드 순서대로 하나씩 집어 1번 꼬챙이에 꽂는다. 대시보드에 시작·과일마다·전부 끝남을 알린다."""
        if len(set(fruits)) != len(fruits):
            raise RobotStop(f"같은 과일이 두 번 있습니다: {fruits} (키트박스에서 이름으로 하나씩 찾습니다)")
        SE.emit("SKEWERING")
        for number, name in enumerate(fruits, 1):
            print(f"\n=== {number}/{len(fruits)} {name} ===")
            self.fruit = name
            self.pick_fruit(name)
            self.insert_fruit(xy)
        if len(fruits) > 1:
            SE.emit("ALL_SKEWERED")


def lift_path(x: float, y: float, pick: dict) -> list:
    """집은 뒤 들어 올리는 점들 [(x, y, z)]. 맨 오른쪽 칸은 베이스에서 멀어 그 자리에서 clear_z 까지 못 올린다:
    via_z 까지만 수직으로 올리고, 베이스 쪽으로 pull_mm 당기면서 올린다 (2026-12-03 빈손 실기 확인)."""
    if y >= pick["flipped_if_y_below"]:
        return [(x, y, pick["lift_z"]), (x, y, pick["clear_z"])]
    keep = 1.0 - pick["far_pull_mm"] / float(np.hypot(x, y))
    return [(x, y, pick["lift_z"]), (x, y, pick["far_via_z"]), (x * keep, y * keep, pick["clear_z"])]


def report_stop(reason: str, code: str) -> None:
    """멈춘 이유를 대시보드에 알린다 (첫 줄만, 100자까지)."""
    lines = reason.splitlines()
    SE.emit("RUN_STOPPED", reason=(lines[0][:100] if lines else "꼬치 중단"), stop_code=code)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("fruit", help="YOLO 과일 이름. 쉼표로 여러 개를 주면 그 순서대로 1번 막대에 차례로 꽂는다 (예: strawberry 또는 blueberry,lemon,grape)")
    parser.add_argument("--measure-rod", action="store_true", help="D435 로 1번 막대를 다시 잰다. 기본은 재지 않고 config.yaml 의 고정 좌표를 쓴다")
    parser.add_argument("--skip-rod-measure", action="store_true", help="이제 기본 동작이라 아무 일도 하지 않는다")
    parser.add_argument("--auto", action="store_true", help="Enter 확인 없이 진행한다 (비상정지를 들고 지켜볼 것). [주의] 상황에서는 멈춘다")
    parser.add_argument("--no-notify", action="store_true", help="대시보드(/state_event)에 진행을 보내지 않는다")
    args = parser.parse_args()
    global AUTO
    AUTO = args.auto
    os.environ.pop("FR5_POSE_FILE", None)   # .env 의 상대 경로면 ros/vision 에서 TaughtPoses 가 깨진다 (run_kitting 과 같은 처리)
    config = yaml.safe_load((HERE / "run.yaml").read_text(encoding="utf-8"))
    side = yaml.safe_load((HERE / "config.yaml").read_text(encoding="utf-8"))
    run = SkewerRun(config, side)
    run.fruit = args.fruit
    if not args.no_notify:
        SE.start()                  # 못 열어도 팔 작업은 계속한다
    try:
        check_start_height(run.robot.check().xyz[2], config["start_min_z"])
        run.webcam.frame()
        run.robot.ensure_gripper()
        if run.robot.gripper()[0] == HOLDING:      # 첫 집기에서 그리퍼를 열기 때문에, 뭔가 잡고 있으면 시작하지 않는다
            raise RobotStop("그리퍼에 물건이 있습니다. 비우고 시작하세요")
        xy = run.measure_rod() if args.measure_rod else run.target["xy"]   # 막대는 고정, 좌우는 웹캠으로 맞춘다 (2026-12-03 사용자 지시)
        run.skewer_all([f.strip() for f in args.fruit.split(",") if f.strip()], xy)
        print("끝")
    except (RobotStop, RuntimeError, SystemExit) as stop:
        report_stop(str(stop), "SKEWER_STOP")
        print(f"\n[멈춤] {stop}\n팔은 그 자리에 있고 그리퍼 상태는 그대로입니다.")
        sys.exit(1)
    except KeyboardInterrupt:
        print("\n[중단] 다음 명령은 보내지 않습니다. 팔이 움직이는 중이면 비상 정지를 누르세요.")
        report_stop("사용자 중단", "SKEWER_INTERRUPT")
        sys.exit(130)
    finally:
        SE.stop()


if __name__ == "__main__":
    main()
