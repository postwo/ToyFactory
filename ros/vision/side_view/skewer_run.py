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
import contextlib
import json
import math
import os
import subprocess
import sys
import time
from pathlib import Path

import cv2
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

import detect_mode  # noqa: E402
import rods  # noqa: E402
import state_event as SE  # noqa: E402  (대시보드 /state_event, 키팅과 같은 길)
import motion_guard as MG  # noqa: E402
from robot import HOLDING, Robot, RobotStop  # noqa: E402
import server_order as SO  # noqa: E402
import record as REC  # noqa: E402
from webcam_check import Webcam, shift_of  # noqa: E402
import light_profile  # noqa: E402  (webcam_check 가 ros/vision 을 경로에 넣는다)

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


def scan_once() -> list:
    """팔이 scan_limo 에 있을 때 YOLO 로 한 번 찍어 검출 목록을 준다."""
    done = subprocess.run([str(YOLO_PYTHON), "locate_yolo.py", "--pose", "scan_limo", "--once", "--weights", str(detect_mode.WEIGHTS)],
                          cwd=VISION, capture_output=True, text=True, timeout=120)
    saved = [line.split()[-1] for line in done.stdout.splitlines() if line.startswith("저장 ")]
    if done.returncode != 0 or not saved:
        raise RobotStop("과일 인식 실패:\n" + done.stdout[-800:] + done.stderr[-800:])
    return json.loads(Path(saved[-1]).read_text())


def detect_fruit(name: str, tries: int = 5) -> dict:
    """팔이 scan_limo 에 있을 때 과일을 찾는다. 라이브 화면 3번과 같은 모델(detect_mode)의 이름을 쓴다.
    신뢰도가 하한 근처에서 흔들려(12-03 용과 0.57~0.75) 못 찾으면 새로 찍어 다시 본다. 하한은 낮추지 않는다."""
    for left in range(tries - 1, -1, -1):
        found = scan_once()
        try:
            return pick_detection(name, found)
        except RobotStop as stop:
            if not left:
                return estimate_hole(name, found, stop)
            print(f"  {stop} - 다시 찍습니다 ({left}번 남음)")


HOLE_TOP_REJECT_MM = 15.0    # 구멍 속 깊이를 잘못 읽으면 좌표가 100 mm 넘게 튄다 (12-03 포도). 그런 검출은 버리고 다시 찍는다

HOLE_TOP_X_MAX_MM = 10.0     # 구멍 x 가 윗면 중심에서 이보다 멀면 오검출 (정상은 3~8 mm, 12-04 파인애플 오검출 13.4~13.7)


def pick_detection(name: str, detections: list) -> dict:
    """그 이름이고 구멍 좌표가 있는 검출이 하나일 때만 준다 (화면과 같은 신뢰도 하한)."""
    mine = [r for r in detections if r["fruit"] == name and r["hole_xyz"] is not None and (r.get("yolo_conf") or 0.0) >= detect_mode.MIN_CONF
            and ("xyz" not in r or (math.dist(r["hole_xyz"][:2], r["xyz"][:2]) <= HOLE_TOP_REJECT_MM
                                    and abs(r["hole_xyz"][0] - r["xyz"][0]) <= HOLE_TOP_X_MAX_MM))]
    if len(mine) != 1:
        raise RobotStop(f"{name} 을(를) 하나로 정하지 못했습니다 ({len(mine)}곳)")
    return mine[0]


HOLE_FROM_TOP_X_MM = 5.5     # 구멍 x - 윗면 중심 x. 12-03 실측: 딸기 5.7, 포도 6.3/4.4, 키위 4.1, 그 밖 3~7 (y 는 거의 같다)


def estimate_hole(name: str, detections: list, stop: RobotStop) -> dict:
    """과일은 하나로 보이는데 구멍만 못 찾을 때, 윗면 중심에서 구멍 자리를 어림한다 (12-03 키위).
    잘못 잡으면 그리퍼 값 검사에서 멈추고, 잡힌 치우침은 꼬챙이 위에서 웹캠 맞춤이 흡수한다."""
    mine = [r for r in detections if r["fruit"] == name and (r.get("yolo_conf") or 0.0) >= detect_mode.MIN_CONF]
    if len(mine) != 1:
        raise stop
    top = mine[0]["xyz"]
    print(f"  {name} 구멍을 못 찾아 윗면 중심에서 어림합니다 (x +{HOLE_FROM_TOP_X_MM} mm)")
    return {**mine[0], "hole_xyz": [round(top[0] + HOLE_FROM_TOP_X_MM, 1), top[1], top[2]], "hole_from": "estimate"}


def corrected_hole(hole: list, top: list, pick: dict) -> list:
    """집을 점 검산. 구멍 y 와 윗면 y 는 몇 mm 안에서 같아야 한다. 더 벌어지면 구멍 검출이 틀린 것으로 보고 윗면 y 를 쓴다.
    12-03: 딸기 구멍을 초록 면 옆으로 잡아 y 가 8.6 mm 틀렸고 놓쳤다 (다른 네 과일은 2 mm 이내)."""
    if abs(hole[1] - top[1]) <= pick["hole_top_dy_max_mm"]:
        return hole
    print(f"  집는 점 보정: 구멍 y {hole[1]:.1f} 이 윗면 y {top[1]:.1f} 에서 벗어나 윗면 y 를 씁니다")
    return [hole[0], top[1], *hole[2:]]


class DetectStop(RobotStop):
    """막대에 닿기 전에 밑구멍을 확인하지 못한 멈춤. 올라가서 한 번 더 해 볼 수 있다 (막대 밀림은 여기에 넣지 않는다)."""


class SkewerRun:
    fruit = ""
    rod = 1
    recorder = None     # record.Recorder (main 이 붙인다). 없으면 기록하지 않는다
    photo: dict = {}    # 과일별 손맞춤 기준 사진 (config.yaml skewer_fruit)
    def __init__(self, config: dict, side_config: dict, skewer: int = 1) -> None:
        self.c = config
        self.pick, self.insert, self.speed = config["pick"], config["insert"], config["speed"]
        self.target = side_config["skewer_target"][1]
        self.photo = side_config.get("skewer_fruit", {})
        self.robot = Robot()
        self.webcam = Webcam()
        self.settings = VisionSettings.from_env()
        self.poses = TaughtPoses(self.settings.pose_file)
        self.fruit = ""
        self.rod = skewer

    # 1. 막대 좌표 (빈손)
        if skewer != 1:    # 막대마다 자리, 사진 기준, 밀림 확인 구간, 웹캠의 막대 좌표가 다르다
            self.target = side_config["skewer_target"][skewer]
            self.photo = side_config[f"skewer_fruit_rod{skewer}"]
            self.insert = {**self.insert, "rod_patch": self.target["rod_patch"]}
            rod = side_config["marks"]["rods"][skewer]
            self.webcam.tip, self.webcam.low = tuple(rod["tip"]), tuple(rod["low"])
        # teach_ref.py 로 잰 기준이 있으면 config.yaml 보다 우선한다
        for file in sorted((HERE / "insert_ref").glob(f"taught_rod{skewer}_*.yaml")):
            self.photo = {**self.photo, file.stem.split("_", 2)[2]: yaml.safe_load(file.read_text(encoding="utf-8"))}

    def recording(self, name: str):
        """이 과일 한 번의 자동 기록 (record.py). 기록기가 없으면 아무것도 하지 않는다."""
        if not self.recorder:
            return contextlib.nullcontext()
        return self.recorder.fruit(name, self.rod, self.photo.get(name) or self.photo.get(self.insert.get("default_photo")))

    def record_with(self, recorder) -> None:
        self.recorder = recorder
        if recorder:
            recorder.attach(self)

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
        top = found["xyz"]
        hole = corrected_hole(found["hole_xyz"], top, self.pick)
        if np.hypot(hole[0] - top[0], hole[1] - top[1]) > self.pick["hole_top_max_mm"] + 5.0:
            confirm(f"[주의] 구멍 좌표 {hole[:2]} 가 윗면 {top[:2]} 에서 멉니다. 잘못 잡았을 수 있습니다")
        x, y, rpy = pick_target(hole, self.pick)
        if self.recorder:
            self.recorder.note("detect", found=found, hole=hole, pick_xy=[x, y], rpy=rpy)
        self.robot.grip(100)
        self.robot.move(x, y, self.pick["hover_z"] + 60, rpy, self.speed["travel"])
        self.robot.move(x, y, self.pick["hover_z"], rpy, self.speed["approach"])
        confirm("손가락 가운데에 과일이 오는지 눈으로 확인하세요")
        self.robot.move(x, y, grasp_height(name, self.pick), rpy, self.speed["approach"])
        self.robot.check()
        self.robot.grip(self.pick["gripper_close"], self.pick["gripper_force"])
        time.sleep(self.pick["settle_s"])
        held = self.robot.check_holding()
        print(f"  잡음 {held}%")
        expected = self.photo.get(name, {}).get("grip_percent")
        if expected and abs(held - expected) > self.pick["grip_tol_percent"]:
            raise RobotStop(f"그리퍼 {held}% 가 성공 때({expected}%)와 다릅니다. 잘못 잡았을 수 있습니다")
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
        self.robot.move(x, y, z, self._rpy, self.speed["approach"])
        time.sleep(1.0)
        self._monitor(reference)

    def _shift(self, x, y, new_x, new_y, reference) -> None:
        """막대 가까이에서는 올라간 뒤에 옆으로 옮기고 다시 내려온다."""
        z_up, z_fine, rpy = self.insert["lift_to_shift_z"], self.insert["fine_z"], self._rpy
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

    def _find_hole(self, target, ref: dict, wide_ok: bool = False):
        """밑구멍 (du, u, v). 검출이 깜빡일 수 있어 프레임을 늘려 가며 다시 본다 (12-03 레몬 186)."""
        white = ref.get("white", False)
        offset = self.webcam.hole_offset(near=target, white=white)
        for count in (10, 15):
            if offset is not None:
                break
            time.sleep(1.0)
            offset = self.webcam.hole_offset(count=count, near=target, white=white)
        if offset is None and white and wide_ok:    # 좁은 창에서 다 실패한 흰 과일만, 막대에 닿기 전 높이에서 넓게 한 번 (12-03 용과 10 mm)
            offset = self.webcam.hole_offset(count=15, near=target, white=True, wide=True)
            if offset is not None:
                print("  좁은 창에서 못 찾아 넓은 창에서 찾았습니다")
        return offset

    def _look_from_above(self, z: float, x: float, y: float, ref: dict, start, reference):
        """구멍이 안 보이면 수직으로 올라가 보고(거기서 보이면 맞춘 뒤) 같은 높이로 내려온다. 옆으로 찾아다니지 않는다."""
        up = min(z + 10.0, self.insert["travel_z"])
        rpy, vel = self._rpy, self.speed["approach"]
        print(f"  {z}: 구멍이 안 보여 {up} 로 올라가 다시 봅니다")
        self.robot.check_holding()
        self.robot.move(x, y, up, rpy, vel)
        time.sleep(1.0)
        path = np.array(sorted(ref["path"]), float)
        if up <= path[-1, 0]:
            target = np.array([np.interp(up, path[:, 0], path[:, 1]), np.interp(up, path[:, 0], path[:, 2])])
            offset = self._find_hole(target, ref)
            if offset is not None and np.abs(target - offset[1:]).max() > ref["tol_px"]:
                new = np.array([x, y]) + np.linalg.solve(np.array(ref["px_per_mm"], float), target - offset[1:])
                if np.hypot(*(new - np.array(start, float))) <= self.insert["photo_shift_max_mm"]:
                    x, y = float(new[0]), float(new[1])
                    self.robot.move(x, y, up, rpy, vel)
        self.robot.move(x, y, z, rpy, vel)
        time.sleep(1.0)
        self._monitor(reference)
        return x, y

    def _match_photo(self, z: float, x: float, y: float, ref: dict, start, reference):
        """높이 z 에서 밑구멍이 사진 기준 위치에 오도록 x, y 를 옮긴다. (x, y, 맞음을 확인했는지) 를 준다.
        lift_to_shift_z 보다 낮으면 막대에 걸릴 수 있어 올라가서 옮기고 다시 내려온다."""
        moves_px = np.array(ref["px_per_mm"], float)      # [[du/dx, du/dy], [dv/dx, dv/dy]]
        path = np.array(sorted(ref["path"]), float)       # [[z, u, v]]
        if z < path[0, 0] - 0.05:                         # 이 과일은 이 높이의 기준 사진이 없다
            return x, y, False
        target = np.array([np.interp(z, path[:, 0], path[:, 1]), np.interp(z, path[:, 0], path[:, 2])])
        z_up, rpy, vel = self.insert["lift_to_shift_z"], self._rpy, self.speed["approach"]
        looked_above = False
        for left in (2, 1, 0):
            wide_ok = z >= self.insert["measure_z"] - 0.5
            offset = self._find_hole(target, ref, wide_ok)
            if offset is None and z > self.insert["photo_verify_z"] and not looked_above:
                looked_above = True
                x, y = self._look_from_above(z, x, y, ref, start, reference)
                offset = self._find_hole(target, ref, wide_ok)
            if offset is None:
                if z > self.insert["photo_verify_z"]:
                    raise DetectStop(f"{z} 에서 웹캠이 밑구멍을 못 찾았습니다. 사진 맞춤을 할 수 없어 멈춥니다")
                print(f"  {z}: 구멍이 막대에 가려 안 보임 (막대 밀림만 확인)")
                return x, y, False
            error = target - offset[1:]
            print(f"  {z}: 밑구멍 ({offset[1]:.0f}, {offset[2]:.0f}), 기준 사진과 차이 ({error[0]:+.1f}, {error[1]:+.1f}) px")
            if np.abs(error).max() <= ref["tol_px"]:
                return x, y, True
            if not left:
                break
            new_x, new_y = (float(v) for v in np.array([x, y]) + np.linalg.solve(moves_px, error))
            if np.hypot(new_x - start[0], new_y - start[1]) > self.insert["photo_shift_max_mm"]:
                raise RobotStop("사진 맞춤 이동량이 한도를 넘습니다")
            self.robot.check_holding()
            if z < z_up - 1.0:
                self.robot.move(x, y, z_up, rpy, vel)
                self.robot.move(new_x, new_y, z_up, rpy, vel)
            x, y = new_x, new_y
            self.robot.move(x, y, z, rpy, vel)
            time.sleep(1.0)
            self._monitor(reference)
        raise RobotStop(f"{z} 에서 밑구멍이 기준 사진 위치에 맞지 않습니다")

    def resume(self, name: str) -> None:
        """과일을 잡은 채 막대 위에서 멈춘 자리부터 이어 꽂는다. 아직 막대에 닿지 않은 높이(photo_verify_z 이상)에서만."""
        ref = self.photo.get(name) or self.photo[self.insert["default_photo"]]
        self.fruit, self._rpy = name, ref["rpy"]
        x, y, z = (float(v) for v in self.robot.check().xyz)
        self.robot.check_holding()
        start = np.array(ref["xy"], float)
        if not self.insert["photo_verify_z"] - 0.1 <= z <= self.insert["measure_z"] + 0.1:
            raise RobotStop(f"이어서 꽂기는 z {self.insert['photo_verify_z']}~{self.insert['measure_z']} 에서만 합니다 (지금 {z:.1f})")
        if np.hypot(x - start[0], y - start[1]) > self.insert["photo_shift_max_mm"]:
            raise RobotStop("막대 위가 아닙니다. 이어서 꽂지 않습니다")
        # measure_z 에서 이어 갈 때는 처음처럼 거기서 먼저 맞춘다 (내려간 뒤에 크게 옮기지 않게)
        steps = None if z >= self.insert["measure_z"] - 0.5 else [step for step in self.insert["photo_steps_z"] if step <= z + 0.5]
        self._insert_by_photo(x, y, ref, start, self.webcam.frame(), steps)

    def _insert_by_photo(self, x: float, y: float, ref: dict, start, reference, steps=None) -> None:
        """measure_z 부터 높이마다 사진 기준에 맞추며 내려가 꽂고 놓는다 (12-03 실기: 다섯 과일 성공 순서).
        photo_verify_z 아래에서 한 번도 맞음을 확인하지 못하면 잡은 채 멈춘다."""
        verified = False
        if steps is None:
            x, y, _ = self._match_photo(self.insert["measure_z"], x, y, ref, start, reference)
            steps = self.insert["photo_steps_z"]
        for z in steps:
            if self.target.get("refresh_reference") and z >= self.insert["photo_steps_z"][-1]:    # 180 까지는 아직 닿지 않는다
                self.robot.check_holding()
                self.robot.move(x, y, z, self._rpy, self.speed["approach"])
                time.sleep(1.0)
                reference = self.webcam.frame()
            else:
                self._descend(x, y, z, reference)
            x, y, ok = self._match_photo(z, x, y, ref, start, reference)
            verified = verified or (ok and z <= self.insert["photo_verify_z"])
        if not verified:
            raise DetectStop(f"{self.insert['photo_verify_z']} 아래에서 구멍이 맞는지 확인하지 못했습니다 (과일은 잡고 있음)")
        x, y = self._refine(x, y, ref, reference)
        x, y = self._light_shift(x, y, start, reference)
        confirm(f"z {self.target['release_z']} 까지 내려가 놓습니다")
        x, y = self._push_in(x, y, ref, reference)
        self._release(x, y)

    def _refine(self, x: float, y: float, ref: dict, reference):
        """꽂기 직전에 마지막 맞춤 높이에서 여러 장으로 다시 재서 남은 차이를 없앤다 (12-03 사용자 지시)."""
        z, z_up, rpy, vel = self.insert["photo_steps_z"][-1], self.insert["lift_to_shift_z"], self._rpy, self.speed["approach"]
        path = np.array(sorted(ref["path"]), float)
        target = np.array([np.interp(z, path[:, 0], path[:, 1]), np.interp(z, path[:, 0], path[:, 2])])
        offset = None if z < path[0, 0] - 0.05 else self.webcam.hole_offset(count=15, near=target, white=ref.get("white", False))
        if offset is None:      # 흰 과일은 이 높이에서 안 보인다. 위에서 확인한 값을 그대로 쓴다
            return x, y
        error = target - offset[1:]
        step = np.linalg.solve(np.array(ref["px_per_mm"], float), error)
        print(f"  꽂기 직전 재측정: 차이 ({error[0]:+.1f}, {error[1]:+.1f}) px = x {step[0]:+.2f}, y {step[1]:+.2f} mm")
        if np.abs(error).max() <= self.insert["refine_tol_px"] or np.linalg.norm(step) > self.insert["push_step_mm"]:
            return x, y
        self.robot.move(x, y, z_up, rpy, vel)
        x, y = float(x + step[0]), float(y + step[1])
        self.robot.move(x, y, z_up, rpy, vel)
        self._descend(x, y, z, reference)
        return x, y

    def _light_shift(self, x: float, y: float, start, reference):
        """시간대(light_profile)별 과일 보정을 꽂기 직전에 더한다. 옆 이동은 막대 위 높이로 올라가서 한다."""
        dx, dy = light_profile.get("insert_shift").get(self.fruit, (0.0, 0.0))
        if not (dx or dy):
            return x, y
        if np.hypot(x + dx - start[0], y + dy - start[1]) > self.insert["photo_shift_max_mm"]:
            print(f"  {light_profile.name()} 보정 x {dx:+.1f}, y {dy:+.1f} mm 는 이동 한도를 넘어 더하지 않습니다")
            return x, y
        z, z_up, rpy, vel = self.insert["photo_steps_z"][-1], self.insert["lift_to_shift_z"], self._rpy, self.speed["approach"]
        print(f"  {light_profile.name()} 보정 x {dx:+.1f}, y {dy:+.1f} mm 를 더합니다")
        self.robot.move(x, y, z_up, rpy, vel)
        x, y = float(x + dx), float(y + dy)
        self.robot.move(x, y, z_up, rpy, vel)
        self._descend(x, y, z, reference)
        return x, y

    def _push_in(self, x: float, y: float, ref: dict, reference):
        """photo_final_z 를 따라 내려간다. 막대가 밀리면 막대 위로 빼서 밀린 쪽(구멍이 있는 쪽)으로 조금 옮기고 다시 내린다."""
        moves_px = np.array(ref["px_per_mm"], float)
        z_up, rpy, vel, limit = self.insert["lift_to_shift_z"], self._rpy, self.speed["approach"], self.insert["rod_push_max_px"]
        total = np.zeros(2)
        for left in range(self.insert["push_retries"], -1, -1):
            # 보정할 횟수가 남아 있으면 더 작은 밀림에서도 빼서 다시 맞춘다
            allowed = self.insert["push_correct_px"] if left else limit
            for z in self.insert["photo_final_z"]:
                self.robot.check_holding()
                self.robot.move(x, y, z, rpy, vel)
                time.sleep(1.0)
                du, dv, score = self.webcam.rod_push(reference, self.webcam.frame(), self.insert["rod_patch"])
                print(f"  {z}: 막대 밀림 ({du:+d}, {dv:+d}) px, 일치 {score:.2f}")
                if max(abs(du), abs(dv)) > allowed or score < self.insert["rod_score_min"]:
                    break
            else:
                return x, y
            self.robot.move(x, y, z_up, rpy, vel)    # 수직으로 뺀다
            if not left or score < self.insert["rod_score_min"] or max(abs(du), abs(dv)) > self.insert["push_giveup_px"]:
                raise RobotStop("막대가 밀렸거나 가려졌습니다 (막대 위로 뺀 뒤 잡은 채 멈춤)")
            step = np.linalg.solve(moves_px, -np.array([du, dv], float)) * 0.6
            step *= min(1.0, self.insert["push_step_mm"] / float(np.linalg.norm(step)))
            total += step
            if np.linalg.norm(total) > self.insert["push_total_mm"]:
                raise RobotStop("막대 밀림 보정이 한도를 넘습니다 (잡은 채 멈춤)")
            x, y = float(x + step[0]), float(y + step[1])
            print(f"  밀림 보정 x {step[0]:+.1f}, y {step[1]:+.1f} mm 후 다시 내립니다 (남은 횟수 {left})")
            self.robot.move(x, y, z_up, rpy, vel)

    def _release(self, x: float, y: float) -> None:
        self.robot.check_holding()
        confirm(f"z {self.target['release_z']} 입니다. 파지를 풉니다")
        self.robot.grip(100)
        time.sleep(2.0)
        SE.emit("ITEM_SKEWERED", fruit=self.fruit)     # 대시보드: 1번 꼬챙이에 꽂음
        print(f"  놓음. TCP ({x:.1f}, {y:.1f}), 손 맞춤과 비교하려면 이 값을 기록하세요")
        confirm("수직으로 올라가 scan 자세로 돌아갑니다")
        self.robot.move(x, y, self.insert["travel_z"], self._rpy, self.speed["approach"])
        self.robot.goto(self.c["scan_pose"], self.speed["travel"])

    def insert_fruit(self, xy) -> None:
        # 자기 사진 기준이 없는 과일은 기본 기준(딸기)에 맞춘다. 어긋나면 막대 밀림 보정이 잡는다 (12-03 사용자 지시: 묻지 말고 맞춰 꽂기)
        ref = self.photo.get(self.fruit) or self.photo.get(self.insert.get("default_photo"))
        self._rpy = rpy = ref["rpy"] if ref else self.target["rpy"]
        start = np.array(ref["xy"] if ref else xy, float)
        x, y = float(start[0]), float(start[1])
        confirm(f"1번 위 ({x:.1f}, {y:.1f}) 로 바로 갑니다")
        # 집어 올린 자리에서 곧장 간다 (12-01 사용자 지시: scan_limo 를 거치지 않는다)
        if self.target.get("via_xy"):    # 키트박스에서 먼 막대: 한 번에 550 mm 를 넘지 않게 거쳐 간다 (12-03 2번 604 mm)
            self.robot.move(*self.target["via_xy"], self.insert["travel_z"], rpy, self.speed["travel"])
        self.robot.move(x, y, self.insert["travel_z"], rpy, self.speed["travel"])
        time.sleep(1.0)
        reference = self.webcam.frame()   # 1번 위에서 찍는다. 다른 자세에서는 팔과 케이블이 막대를 가린다
        self.robot.move(x, y, self.insert["measure_z"], rpy, self.speed["approach"])
        if self.target.get("refresh_reference"):    # 2번은 팔이 배경이라 높이가 바뀌면 화면이 달라진다. 닿기 전 높이에서 기준을 다시 찍는다
            time.sleep(1.0)
            reference = self.webcam.frame()
        self._monitor(reference)

        if ref:    # 손맞춤 사진이 있는 과일: 맞추고 꽂고 놓기까지
            try:
                self._insert_by_photo(x, y, ref, start, reference)
            except DetectStop as stop:    # 막대에 닿기 전의 검출 실패만 한 번 다시 한다. 밀림 멈춤은 그대로 멈춘다
                print(f"  {stop}\n  {self.insert['measure_z']} 로 올라가 처음부터 한 번 더 맞춥니다")
                self.robot.check_holding()
                x, y = (float(v) for v in self.robot.check().xyz[:2])
                self.robot.move(x, y, self.insert["measure_z"], rpy, self.speed["approach"])
                time.sleep(1.0)
                if self.target.get("refresh_reference"):
                    reference = self.webcam.frame()
                self._insert_by_photo(x, y, ref, start, reference)
            return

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
        self._release(x, y)

    def skewer_all(self, fruits: list, xy, order=None) -> None:
        """과일을 하나씩 집어 1번 꼬챙이에 꽂는다. order(server_order)가 있으면 과일마다 서버에서 다음 것을 받고,
        없으면 받은 순서대로 한다. 대시보드에 시작·과일마다·전부 끝남을 알린다."""
        if len(set(fruits)) != len(fruits):
            raise RobotStop(f"같은 과일이 두 번 있습니다: {fruits} (키트박스에서 이름으로 하나씩 찾습니다)")
        SE.emit("SKEWERING")
        for number, name in enumerate(fruit_sequence(fruits, order), 1):
            print(f"\n=== {number}/{len(fruits)} {name} ===")
            self.fruit = name
            with self.recording(name):
                self.pick_fruit(name)
                self.insert_fruit(xy)
        if len(fruits) > 1:
            SE.emit("ALL_SKEWERED")


def fruit_sequence(fruits: list, order=None):
    """꽂을 과일을 차례로. 서버 주문은 일시정지가 풀린 뒤에 물어야 그 사이에 바꾼 순서가 들어간다."""
    if order is None:
        yield from fruits
        return
    while True:
        MG.gate()
        name = order.next()
        if name is None:
            return
        yield name


def lift_path(x: float, y: float, pick: dict) -> list:
    """집은 뒤 들어 올리는 점들 [(x, y, z)]. 맨 오른쪽 칸은 베이스에서 멀어 그 자리에서 clear_z 까지 못 올린다:
    via_z 까지만 수직으로 올리고, 베이스 쪽으로 pull_mm 당기면서 올린다 (2026-12-03 빈손 실기 확인)."""
    if y >= pick["flipped_if_y_below"]:
        return [(x, y, pick["lift_z"]), (x, y, pick["clear_z"])]
    keep = 1.0 - pick["far_pull_mm"] / float(np.hypot(x, y))
    return [(x, y, pick["lift_z"]), (x, y, pick["far_via_z"]), (x * keep, y * keep, pick["clear_z"])]


def plan_groups(text: str, default_skewer: int) -> list:
    """'strawberry,lemon@2' -> [(1, ['strawberry']), (2, ['lemon'])]. @N 이 없으면 --skewer 막대. 적은 순서를 지킨다."""
    groups: list = []
    for item in (part.strip() for part in text.split(",") if part.strip()):
        name, _, rod = item.partition("@")
        number = int(rod) if rod else default_skewer
        if number not in (1, 2):
            raise RobotStop(f"막대 번호는 1 또는 2 입니다: {item}")
        if groups and groups[-1][0] == number:
            groups[-1][1].append(name)
        else:
            groups.append((number, [name]))
    return groups


def rod_problems(reference: np.ndarray, frame: np.ndarray, check: dict, skewers: list) -> list:
    """scan 자세에서 본 막대가 빈 막대 기준 사진과 같은지. 웹캠·막대가 움직였거나 막대에 과일이 남아 있으면 알려 준다."""
    problems = []
    for number in skewers:
        du, dv, score = shift_of(reference, frame, check["tips"][number], 20)
        if score < check["tip_min_score"] or max(abs(du), abs(dv)) > check["tip_max_px"]:
            problems.append(f"{number}번 막대 끝이 기준과 다릅니다 (이동 {du:+d},{dv:+d} px, 일치 {score:.2f}). 웹캠이나 막대를 확인하세요")
        du, dv, score = shift_of(reference, frame, check["stack"][number], 20)
        if score < check["stack_min_score"]:
            problems.append(f"{number}번 막대에 과일이 남아 있거나 가려졌습니다 (일치 {score:.2f}). 비우고 시작하세요")
    return problems


def missing_fruits(names: list, detections: list) -> list:
    """주문한 과일 중 키트박스에서 하나로 보이지 않는 것."""
    seen = [r["fruit"] for r in detections if (r.get("yolo_conf") or 0.0) >= detect_mode.MIN_CONF]
    return [name for name in names if seen.count(name) != 1]


def preflight(run, groups: list, tries: int = 5) -> None:
    """집기 전에 전부 확인한다: 막대·웹캠 위치, 막대가 비었는지, 주문한 과일이 다 있는지."""
    check = run.c["preflight"]
    run.robot.goto(run.c["scan_pose"], run.speed["travel"])
    time.sleep(1.5)
    problems = rod_problems(cv2.imread(str(HERE / check["reference"])), run.webcam.frame(), check, sorted({n for n, _ in groups}))
    if problems:
        raise RobotStop("시작 전 점검: " + " / ".join(problems))
    wanted = [name for _, names in groups for name in names]
    for _ in range(tries):
        wanted = missing_fruits(wanted, scan_once())
        if not wanted:
            print("  시작 전 점검 통과: 막대, 웹캠, 과일")
            return
    raise RobotStop(f"시작 전 점검: 키트박스에서 못 찾은 과일 {wanted}")


def report_stop(reason: str, code: str) -> None:
    """멈춘 이유를 대시보드에 알린다 (첫 줄만, 100자까지)."""
    lines = reason.splitlines()
    SE.emit("RUN_STOPPED", reason=(lines[0][:100] if lines else "꼬치 중단"), stop_code=code)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("fruit", help="이름@2 처럼 쓰면 그 과일만 2번 막대. YOLO 과일 이름. 쉼표로 여러 개를 주면 그 순서대로 1번 막대에 차례로 꽂는다 (예: strawberry 또는 blueberry,lemon,grape)")
    parser.add_argument("--skewer", type=int, default=1, choices=(1, 2), help="꽂을 막대 번호")
    parser.add_argument("--no-preflight", action="store_true", help="시작 전 점검(막대·웹캠·과일)을 건너뛴다. 일부만 꽂힌 막대에 이어서 꽂을 때만")
    parser.add_argument("--resume", action="store_true", help="과일 하나를 잡은 채 막대 위(z 183~200)에서 멈췄을 때, 그 자리부터 맞추고 꽂는다")
    parser.add_argument("--measure-rod", action="store_true", help="D435 로 1번 막대를 다시 잰다. 기본은 재지 않고 config.yaml 의 고정 좌표를 쓴다")
    parser.add_argument("--skip-rod-measure", action="store_true", help="이제 기본 동작이라 아무 일도 하지 않는다")
    parser.add_argument("--auto", action="store_true", help="Enter 확인 없이 진행한다 (비상정지를 들고 지켜볼 것). [주의] 상황에서는 멈춘다")
    parser.add_argument("--server-order", action="store_true", help="메인 서버에 주문을 만들고 과일마다 다음 순서를 받는다 (토톡의 순서 변경 반영)")
    parser.add_argument("--no-record", action="store_true", help="삽입 자동 기록(results/skewer_data)을 남기지 않는다")
    parser.add_argument("--no-notify", action="store_true", help="대시보드(/state_event)에 진행을 보내지 않는다")
    args = parser.parse_args()
    global AUTO
    AUTO = args.auto
    os.environ.pop("FR5_POSE_FILE", None)   # .env 의 상대 경로면 ros/vision 에서 TaughtPoses 가 깨진다 (run_kitting 과 같은 처리)
    config = yaml.safe_load((HERE / "run.yaml").read_text(encoding="utf-8"))
    side = yaml.safe_load((HERE / "config.yaml").read_text(encoding="utf-8"))
    groups = plan_groups(args.fruit, args.skewer)
    run = SkewerRun(config, side, groups[0][0])
    run.fruit = args.fruit
    recorder = None if args.no_record else REC.Recorder(run.settings.results_dir / "skewer_data")
    run.record_with(recorder)
    if not args.no_notify:
        SE.start()                  # 못 열어도 팔 작업은 계속한다
    guard = order = None
    try:
        guard = MG.attach(run.settings.results_dir / "kitting" / f"pause_skewer_{os.getpid()}", SE.receiver(), SE.emit)
        if args.resume:
            if len(groups) != 1 or len(groups[0][1]) != 1:
                raise RobotStop("--resume 은 잡고 있는 과일 하나만 줍니다")
            run.webcam.frame()
            run.fruit = groups[0][1][0]
            with run.recording(groups[0][1][0]):
                run.resume(groups[0][1][0])
            print("끝")
            return
        check_start_height(run.robot.check().xyz[2], config["start_min_z"])
        run.webcam.frame()
        run.robot.ensure_gripper()
        if run.robot.gripper()[0] == HOLDING:      # 첫 집기에서 그리퍼를 열기 때문에, 뭔가 잡고 있으면 시작하지 않는다
            raise RobotStop("그리퍼에 물건이 있습니다. 비우고 시작하세요")
        if not args.no_preflight:
            preflight(run, groups)
        for index, (number, names) in enumerate(groups):
            if index:
                run = SkewerRun(config, side, number)
                run.record_with(recorder)
            print(f"\n##### {number}번 꼬챙이: {', '.join(names)}")
            SE.set_round(number)              # 대시보드의 라운드 = 꼬챙이 번호
            xy = run.measure_rod() if args.measure_rod else run.target["xy"]   # 막대는 고정, 좌우는 웹캠으로 맞춘다 (2026-12-03 사용자 지시)
            order = SO.ServerOrder.open(names) if args.server_order else None
            run.skewer_all(names, xy, order)
            if order is not None:
                order.close(True)
                order = None
        print("끝")
    except (RobotStop, RuntimeError, SystemExit) as stop:
        report_stop(str(stop), MG.ESTOP_CODE if MG.stopped() else "SKEWER_STOP")
        print(f"\n[멈춤] {stop}\n팔은 그 자리에 있고 그리퍼 상태는 그대로입니다.")
        sys.exit(1)
    except KeyboardInterrupt:
        if MG.stopped():            # 대시보드 비상정지가 주 스레드를 끊었다
            report_stop("대시보드 비상정지로 멈췄습니다", MG.ESTOP_CODE)
            print("\n[멈춤] 대시보드 비상정지. 팔은 그 자리에 있고 그리퍼 상태는 그대로입니다.")
            sys.exit(1)
        print("\n[중단] 다음 명령은 보내지 않습니다. 팔이 움직이는 중이면 비상 정지를 누르세요.")
        report_stop("사용자 중단", "SKEWER_INTERRUPT")
        sys.exit(130)
    finally:
        if order is not None:       # 끝까지 못 갔다
            order.close(False, "꼬치 작업이 중간에 멈춤")
        if guard is not None:
            guard.close()
        SE.stop()


if __name__ == "__main__":
    main()
