#!/usr/bin/env python3
"""실물 시험 사진 촬영 도구: ChArUco 보드 위의 과일 블록을 찍고 구멍 정답을 계산해 저장한다.

로봇을 움직이지 않는다. ROS 토픽을 구독만 한다 (카메라, /fr5/joint_states).
팔은 미리 scan_workbox_r 자세로 옮겨 정지시켜 둔다.

실행 (저장소 루트에서, 카메라가 다른 PC 에 있으면 ROS_LOCALHOST_ONLY=0):
  source /opt/ros/humble/setup.bash
  python3 tools/capture_real_test.py --check         # 먼저 카메라·관절 토픽이 들어오는지 확인
  python3 tools/capture_real_test.py                 # 토픽이 있는 ROS 도메인을 87, 1, 0 순으로 찾는다
  python3 tools/capture_real_test.py --compressed    # 압축 영상으로 받기 (네트워크가 느릴 때)

필요: numpy, OpenCV 4.7 이상 (cv2.aruco.CharucoDetector).

키
  0~9   과일 선택            u / l   세움(구멍이 위) / 누움
  ← →   누움: 구멍 축이 보드 X (빨간 축)        ↑ ↓   누움: 구멍 축이 보드 Y (초록 축)
  c     칸 번호 입력 (숫자 후 Enter, Esc 취소)
  i     세움에서 위아래 뒤집힘 (모형의 아래쪽이 위)
  g     누움에서 바닥에 닿은 면: 무늬 면 <-> 옆면
  f     자유 모드 (정답 없음)
  Enter 1초 동안 화면과 팔이 안 움직이면 저장        z  방금 저장한 것 취소        q  끝내기

저장: data/real_test/<날짜>/<번호>_<과일>_<자세>/ (color.png, depth.png, meta.json, label_check.png)
끝낼 때(q) data/real_test/summary.csv 와 real_test_<시각>.zip 을 만든다. 취소한 것은 들어가지 않는다.

칸 번호: 보드의 모든 네모를 원점 쪽부터 X 방향으로 세며 1 부터 매긴다 (미리보기에 표시된다).
블록은 윤곽의 가운데가 칸 가운데에 오고, 누움이면 구멍 축이 보드 격자와 나란하게 놓는다.

정답의 한계: 블록 치수는 모형(MuJoCo 메시) 값이고, 놓는 위치의 오차는 그대로 정답 오차가 된다.
미리보기의 점과 선이 실물 구멍과 겹치는지 보고 저장한다.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import os
import shutil
import sys
import threading
import time
import zipfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional

import cv2
import numpy as np

REPO = Path(__file__).resolve().parents[1]
PIECES_INFO = REPO / "ros/sim/fr5_mujoco/pieces_info.json"
MESH_DIR = REPO / "ros/sim/fr5_mujoco/meshes/pieces"
# 모형 이름 <-> 팀 영어 ID 의 기준 표 (Unity 와 같이 쓴다)
BLOCK_NAMES = REPO / "unity/Packing_MediaPipe/Assets/ToyFactory/Blocks/fruit_blocks.json"

# 숫자 키 0~9 의 순서 (Detection.msg 의 class_name 순서와 같다)
FRUIT_IDS = ("strawberry", "watermelon", "blueberry", "dragonfruit", "lemon",
             "grape", "orange", "pineapple", "kiwi", "starfruit")

RIM_RADIUS_M = 0.0064   # 구멍(반지름 6 mm)보다 0.4 mm 바깥의 겉면 높이로 입구를 정한다 (Unity HoleRim 과 같음)
RIM_SAMPLES = 64

GOAL = {"upright": 1, "lying": 2}      # 과일마다 모을 장수

MIN_CORNERS = 8
MAX_RMS_PX = 1.0

STABLE_SECONDS = 1.0
STABLE_MIN_FRAMES = 5
MOTION_PIXEL_DIFF = 18          # 흐림 처리한 밝기가 이만큼 넘게 바뀐 픽셀을 '움직임'으로 본다
MOTION_MAX_FRACTION = 0.002     # 이 비율을 넘으면 저장하지 않는다
JOINT_MAX_CHANGE_DEG = 0.1
MAX_FRAME_AGE_S = 1.0
MAX_DEPTH_SKEW_S = 0.2

# OpenCV waitKeyEx 값: Linux(X11) 와 Windows
ARROW_X = {65361, 65363, 2424832, 2555904}
ARROW_Y = {65362, 65364, 2490368, 2621440}
AXIS_EXTENSION_M = 0.02
ENTER = {13, 10, 65421}
BACKSPACE = {8, 65288}
ESC = {27}


# ---------------------------------------------------------------- 블록 모형

@dataclass(frozen=True)
class Block:
    """블록 좌표 [m]: 원점은 모형 중심, +Z 가 구멍 축(A 쪽), X 는 가로, Y 는 두께."""
    fruit: str
    model: str
    entry_a: float      # A(+Z) 입구 높이
    entry_b: float      # B(-Z) 입구 높이 (음수)
    z_min: float
    z_max: float
    half_x: float
    half_y: float


def load_obj(path: Path):
    vertices, faces = [], []
    for line in path.read_text().splitlines():
        if line.startswith("v "):
            vertices.append([float(v) for v in line.split()[1:4]])
        elif line.startswith("f "):
            faces.append([int(p.split("/")[0]) - 1 for p in line.split()[1:4]])
    return np.array(vertices), np.array(faces)


def rim_height(vertices: np.ndarray, faces: np.ndarray, side: int, radius: float = RIM_RADIUS_M,
               samples: int = RIM_SAMPLES) -> float:
    """구멍 둘레의 원 위에서 Z 축에 나란한 직선이 겉면과 만나는 가장 바깥 높이의 평균. side +1 위, -1 아래."""
    a, b, c = (vertices[faces[:, i]] for i in range(3))
    det = (b[:, 1] - c[:, 1]) * (a[:, 0] - c[:, 0]) + (c[:, 0] - b[:, 0]) * (a[:, 1] - c[:, 1])
    ok = np.abs(det) > 1e-14
    a, b, c, det = a[ok], b[ok], c[ok], det[ok]
    heights = []
    for angle in 2 * math.pi * np.arange(samples) / samples:
        x, y = radius * math.cos(angle), radius * math.sin(angle)
        u = ((b[:, 1] - c[:, 1]) * (x - c[:, 0]) + (c[:, 0] - b[:, 0]) * (y - c[:, 1])) / det
        v = ((c[:, 1] - a[:, 1]) * (x - c[:, 0]) + (a[:, 0] - c[:, 0]) * (y - c[:, 1])) / det
        w = 1 - u - v
        hit = (u >= -1e-6) & (v >= -1e-6) & (w >= -1e-6)
        if not hit.any():
            raise ValueError("구멍 둘레에 겉면이 없습니다")
        z = u[hit] * a[hit, 2] + v[hit] * b[hit, 2] + w[hit] * c[hit, 2]
        heights.append(z.max() if side > 0 else z.min())
    return float(np.mean(heights))


class BlockLibrary:
    def __init__(self, names_file: Path = BLOCK_NAMES, pieces_file: Path = PIECES_INFO, mesh_dir: Path = MESH_DIR):
        if not names_file.exists():
            raise FileNotFoundError(f"블록 이름 표가 없습니다: {names_file}")
        names = json.loads(names_file.read_text(encoding="utf-8"))["blocks"]
        self._model = {b["classId"]: b["model"] for b in names}
        self._pieces = json.loads(pieces_file.read_text(encoding="utf-8"))
        self._mesh_dir = mesh_dir
        self._cache = {}
        missing = [f for f in FRUIT_IDS if self._model.get(f) not in self._pieces]
        if missing:
            raise ValueError(f"이름 표나 pieces_info.json 에 없는 과일: {missing}")

    def get(self, fruit: str) -> Block:
        if fruit not in self._cache:
            model = self._model[fruit]
            v, f = load_obj(self._mesh_dir / f"{model}.obj")
            info = self._pieces[model]
            # 메시와 pieces_info.json 이 서로 다른 판이면 조용히 틀린 정답이 나오므로 크기를 맞춰 본다.
            if abs(np.ptp(v[:, 2]) / 2 - info["half_h"]) > 0.0005:
                raise ValueError(f"{model}: 메시 높이와 pieces_info.json 의 half_h 가 다릅니다")
            self._cache[fruit] = Block(
                fruit, model, rim_height(v, f, 1), rim_height(v, f, -1),
                float(v[:, 2].min()), float(v[:, 2].max()),
                float(np.ptp(v[:, 0]) / 2), float(info["half_t"]))
        return self._cache[fruit]


# ---------------------------------------------------------------- 보드

@dataclass(frozen=True)
class BoardSpec:
    squares_x: int = 6
    squares_y: int = 9
    square_mm: float = 25.0      # ros/vision/charuco_handeye.py 와 같은 보드
    marker_mm: float = 18.0      # 저장소에도 '사진 비율로 어림' 이라고 적힌 값
    dictionary: str = "DICT_4X4_50"

    @property
    def cell_count(self) -> int:
        return self.squares_x * self.squares_y

    def cell_center(self, cell: int) -> np.ndarray:
        """칸 번호(1부터) 가운데의 보드 좌표 [m]."""
        if not 1 <= cell <= self.cell_count:
            raise ValueError(f"칸 번호는 1~{self.cell_count} 입니다")
        row, col = divmod(cell - 1, self.squares_x)
        s = self.square_mm / 1000.0
        return np.array([(col + 0.5) * s, (row + 0.5) * s, 0.0])


@dataclass
class BoardPose:
    rvec: np.ndarray
    tvec: np.ndarray            # [m], 카메라 광학 좌표계
    rms_px: float
    corners: np.ndarray
    ids: np.ndarray

    @property
    def rotation(self) -> np.ndarray:
        return cv2.Rodrigues(self.rvec)[0]

    def to_camera(self, points: np.ndarray) -> np.ndarray:
        return np.asarray(points, float) @ self.rotation.T + self.tvec

    @property
    def up_in_board(self) -> np.ndarray:
        """보드 면에서 카메라 쪽(위)을 향하는 보드 좌표 방향. OpenCV 판마다 보드 Z 의 방향이 달라 자세로 정한다."""
        normal = self.rotation[:, 2]
        return np.array([0.0, 0.0, 1.0 if normal @ -self.tvec > 0 else -1.0])


class BoardDetector:
    def __init__(self, spec: BoardSpec):
        if not hasattr(cv2.aruco, "CharucoDetector"):
            raise RuntimeError(f"OpenCV 4.7 이상이 필요합니다 (지금 {cv2.__version__})")
        dictionary = cv2.aruco.getPredefinedDictionary(getattr(cv2.aruco, spec.dictionary))
        self.board = cv2.aruco.CharucoBoard((spec.squares_x, spec.squares_y), spec.square_mm / 1000.0,
                                            spec.marker_mm / 1000.0, dictionary)
        self._detector = cv2.aruco.CharucoDetector(self.board)

    def detect(self, bgr: np.ndarray, k: np.ndarray, d: np.ndarray) -> Optional[BoardPose]:
        gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
        corners, ids, _, _ = self._detector.detectBoard(gray)
        if ids is None or len(ids) < MIN_CORNERS:
            return None
        obj = np.asarray(self.board.getChessboardCorners(), float)[ids.ravel()]
        if np.linalg.matrix_rank(obj[:, :2] - obj[:, :2].mean(0), tol=1e-6) < 2:
            return None     # 한 직선 위의 모서리만으로는 자세가 정해지지 않는다
        img = corners.reshape(-1, 2).astype(float)
        ok, rvec, tvec = cv2.solvePnP(obj, img, k, d, flags=cv2.SOLVEPNP_ITERATIVE)
        if not ok or tvec.ravel()[2] <= 0:
            return None
        projected, _ = cv2.projectPoints(obj, rvec, tvec, k, d)
        rms = float(np.sqrt(np.mean(np.sum((projected.reshape(-1, 2) - img) ** 2, axis=1))))
        if rms > MAX_RMS_PX:
            return None
        return BoardPose(rvec.ravel(), tvec.ravel(), rms, img, ids.ravel())


# ---------------------------------------------------------------- 선택 상태와 키

@dataclass
class Selection:
    fruit: Optional[str] = None
    posture: Optional[str] = None       # "upright" | "lying"
    axis: Optional[str] = None          # 누움: "x" | "y" (보드 축)
    cell: Optional[int] = None
    free: bool = False
    flipped: bool = False               # 세움: 모형의 아래(B)가 위
    resting: str = "face"               # 누움: 바닥에 닿은 면 "face"(무늬 면) | "side"
    cell_input: Optional[str] = None    # 칸 번호를 입력하는 중이면 지금까지의 숫자
    message: str = ""

    def missing(self) -> list:
        if self.free:
            return []
        need = [name for name, value in (("fruit(0-9)", self.fruit), ("posture(u/l)", self.posture),
                                         ("cell(c)", self.cell)) if value is None]
        if self.posture == "lying" and self.axis is None:
            need.append("axis(arrows)")
        return need

    def handle(self, key: int, cell_count: int) -> Optional[str]:
        """키 하나를 반영한다. 바깥에서 할 일이 있으면 "capture" | "undo" | "quit" 를 돌려준다."""
        char = chr(key).lower() if 0 <= key < 128 else ""
        if self.cell_input is not None:
            self._type_cell(key, char, cell_count)
            return None
        if key in ENTER:
            return "capture"
        if char == "z":
            return "undo"
        if char == "q":
            return "quit"
        if char.isdigit():
            self.fruit = FRUIT_IDS[int(char)]
        elif char == "u":
            self.posture, self.axis = "upright", None
        elif char == "l":
            self.posture = "lying"
        elif key in ARROW_X or key in ARROW_Y:
            if self.posture == "lying":
                self.axis = "x" if key in ARROW_X else "y"
            else:
                self.message = "arrows work only when lying (l)"
        elif char == "c":
            self.cell_input = ""
        elif char == "f":
            self.free = not self.free
        elif char == "i":
            self.flipped = not self.flipped
        elif char == "g":
            self.resting = "side" if self.resting == "face" else "face"
        return None

    def _type_cell(self, key: int, char: str, cell_count: int) -> None:
        if char.isdigit():
            self.cell_input = (self.cell_input + char)[:3]
        elif key in BACKSPACE:
            self.cell_input = self.cell_input[:-1]
        elif key in ESC:
            self.cell_input = None
        elif key in ENTER:
            number = int(self.cell_input) if self.cell_input else 0
            if 1 <= number <= cell_count:
                self.cell = number
            else:
                self.message = f"cell must be 1-{cell_count}"
            self.cell_input = None


# ---------------------------------------------------------------- 정답

def canonical_axis(axis: np.ndarray) -> np.ndarray:
    """방향 없는 축의 표기를 하나로: 카메라 쪽(z 음수)을 향하게, z 가 0 이면 x, y 순으로 양수."""
    a = axis / np.linalg.norm(axis)
    for value, sign in ((a[2], -1), (a[0], 1), (a[1], 1)):
        if abs(value) > 1e-9:
            return a if value * sign > 0 else -a
    return a


def hole_ground_truth(block: Block, selection: Selection, spec: BoardSpec, pose: BoardPose,
                      k: np.ndarray, d: np.ndarray, size: tuple) -> dict:
    """보드 자세 + 칸 + 블록 크기 + 놓은 자세 -> 구멍 중심, 축, 입구 두 점 (카메라 광학 좌표 [m], 픽셀)."""
    up = pose.up_in_board
    base = spec.cell_center(selection.cell)
    if selection.posture == "upright":
        axis = up
        if selection.flipped:       # 바닥에 A 쪽이 닿는다
            height = block.z_max
            ends = [("A", height - block.entry_a, -up), ("B", height - block.entry_b, up)]
        else:
            height = -block.z_min
            ends = [("A", height + block.entry_a, up), ("B", height + block.entry_b, -up)]
        entrances = [(name, base + up * h, outward) for name, h, outward in ends]
        uncertainty, signed = 0.0, True
    else:
        axis = np.array([1.0, 0.0, 0.0]) if selection.axis == "x" else np.array([0.0, 1.0, 0.0])
        height = block.half_y if selection.resting == "face" else block.half_x
        half = (block.entry_a - block.entry_b) / 2
        middle = base + up * height
        entrances = [("plus", middle + axis * half, axis), ("minus", middle - axis * half, -axis)]
        # 어느 끝이 A 인지 모르므로, 두 입구의 가운데가 모형 중심에서 벗어난 만큼이 불확실하다.
        uncertainty, signed = abs(block.entry_a + block.entry_b) / 2 * 1000.0, False

    points = np.array([p for _, p, _ in entrances])
    in_camera = pose.to_camera(points)
    pixels, _ = cv2.projectPoints(points, pose.rvec, pose.tvec, k, d)
    result = []
    for (name, _, outward), cam, (u, v) in zip(entrances, in_camera, pixels.reshape(-1, 2)):
        result.append({
            "name": name,
            "camera_m": cam.tolist(),
            "pixel": [float(u), float(v)],
            "in_image": bool(0 <= u < size[0] and 0 <= v < size[1]),
            # 입구 면이 카메라 쪽을 향하는가 (다른 물체에 가려졌는지는 보지 않는다)
            "faces_camera": bool((pose.rotation @ outward) @ -cam > 0),
        })
    return {
        "hole_center_camera_m": in_camera.mean(0).tolist(),
        "hole_axis_camera": canonical_axis(pose.rotation @ axis).tolist(),
        "hole_axis_board": [float(abs(v)) for v in axis],
        "entrances": result,
        "entrance_names_known": signed,
        "center_uncertainty_mm": round(uncertainty, 2),
        "block_model": block.model,
        "block_size_mm": {"hole_length": round((block.entry_a - block.entry_b) * 1000, 3),
                          "axis_height_above_board": round(float(in_height(base, up, points)) * 1000, 3)},
    }


def in_height(base: np.ndarray, up: np.ndarray, points: np.ndarray) -> float:
    """입구 두 점 가운데의 보드 위 높이 [m]."""
    return float((points.mean(0) - base) @ up)


# ---------------------------------------------------------------- 영상과 안정 판정

@dataclass
class Frame:
    color: np.ndarray
    stamp: float                    # 메시지 시각 [s]
    received: float                 # 받은 시각 (monotonic)
    depth: Optional[np.ndarray] = None


@dataclass
class CameraInfo:
    width: int
    height: int
    k: np.ndarray
    d: np.ndarray
    model: str = ""
    frame_id: str = ""


@dataclass
class Joints:
    names: list
    position: list                  # [rad]
    stamp: float
    received: float


def motion_fraction(a: np.ndarray, b: np.ndarray) -> float:
    def small(image):
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        gray = cv2.resize(gray, (480, round(480 * gray.shape[0] / gray.shape[1])), interpolation=cv2.INTER_AREA)
        return cv2.GaussianBlur(gray, (5, 5), 0)
    return float(np.mean(cv2.absdiff(small(a), small(b)) > MOTION_PIXEL_DIFF))


class StabilityWindow:
    """1초 동안의 영상과 관절값을 모아, 화면(손)과 팔이 가만히 있었는지 본다.

    밝기 변화만 보므로 화면 안에서 완전히 멈춘 손은 알아채지 못한다.
    """

    def __init__(self, seconds: float = STABLE_SECONDS, motion_limit: float = MOTION_MAX_FRACTION):
        self.seconds = seconds
        self.motion_limit = motion_limit
        self.frames: list = []
        self.joints: list = []
        self.motion = 0.0
        self.problem: Optional[str] = None
        self._start: Optional[float] = None

    def add(self, now: float, frame: Optional[Frame], joints: Optional[Joints]) -> bool:
        """한 번 갱신한다. 판정이 끝나면 True (실패하면 problem 에 이유)."""
        if self._start is None:
            self._start = now
        if frame is not None and frame.received >= self._start and \
                (not self.frames or frame.stamp != self.frames[-1].stamp):
            if self.frames:
                # 바로 앞 장(빠른 움직임)과 첫 장(느린 움직임) 둘 다와 비교한다.
                moved = max(motion_fraction(self.frames[-1].color, frame.color),
                            motion_fraction(self.frames[0].color, frame.color))
                self.motion = max(self.motion, moved)
                if moved > self.motion_limit:
                    self.problem = f"image is moving (hand?) {moved:.4f} > {self.motion_limit}"
                    return True
            self.frames.append(frame)
        if joints is not None and joints.received >= self._start:
            self.joints.append(joints)
            change = np.degrees(np.abs(np.subtract(joints.position, self.joints[0].position))).max()
            if change > JOINT_MAX_CHANGE_DEG:
                self.problem = "robot joints are changing"
                return True
        if now - self._start < self.seconds:
            return False
        if len(self.frames) < STABLE_MIN_FRAMES:
            # 영상이 느리면 장수가 찰 때까지 조금 더 기다린다.
            if now - self._start < self.seconds * 3:
                return False
            self.problem = f"too few frames ({len(self.frames)})"
        return True


# ---------------------------------------------------------------- 저장

def write_png(path: Path, image: np.ndarray) -> None:
    ok, data = cv2.imencode(".png", image)
    if not ok:
        raise IOError(f"PNG 로 바꾸지 못했습니다: {path}")
    path.write_bytes(data.tobytes())


class CaptureStore:
    """<root>/<날짜>/<번호>_<이름>/ 에 저장한다. 취소한 것은 지우지 않고 _cancelled/ 로 옮긴다."""

    def __init__(self, root: Path):
        self.root = Path(root)
        self._saved: list = []          # 이번 실행에서 저장한 폴더만 취소할 수 있다

    def save(self, when: datetime, label: str, color: np.ndarray, depth: Optional[np.ndarray],
             meta: dict, check: Optional[np.ndarray] = None) -> Path:
        day = self.root / when.strftime("%Y-%m-%d")
        day.mkdir(parents=True, exist_ok=True)
        used = [int(p.name.split("_")[0]) for p in [*day.iterdir(), *day.glob("_cancelled/*")]
                if p.name.split("_")[0].isdigit()]
        target = day / f"{max(used, default=0) + 1:04d}_{label}"
        temp = day / f".writing_{target.name}"
        temp.mkdir()
        write_png(temp / "color.png", color)
        if depth is not None:
            write_png(temp / "depth.png", depth.astype(np.uint16))
        if check is not None:
            write_png(temp / "label_check.png", check)
        (temp / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
        temp.rename(target)             # 중간에 끊겨도 반쯤 저장된 폴더가 자료로 섞이지 않게
        self._saved.append(target)
        return target

    def undo(self) -> Optional[Path]:
        if not self._saved:
            return None
        last = self._saved.pop()
        trash = last.parent / "_cancelled"
        trash.mkdir(exist_ok=True)
        return Path(shutil.move(str(last), str(trash / last.name)))

    def captures(self) -> list:
        """저장돼 있는 (폴더, meta) 전부. 취소한 것과 쓰다 만 것은 뺀다. 이전 실행에서 저장한 것도 센다."""
        found = []
        for meta_file in sorted(self.root.glob("*/*/meta.json")):
            folder = meta_file.parent
            if folder.name.startswith((".", "_")) or folder.parent.name.startswith((".", "_")):
                continue
            found.append((folder, json.loads(meta_file.read_text(encoding="utf-8"))))
        return found

    def progress(self) -> dict:
        counts = {fruit: dict.fromkeys(GOAL, 0) for fruit in FRUIT_IDS}
        free = 0
        for _, meta in self.captures():
            if meta.get("free_mode"):
                free += 1
            elif meta.get("fruit") in counts and meta.get("posture") in GOAL:
                counts[meta["fruit"]][meta["posture"]] += 1
        return {"fruits": counts, "free": free}

    def export(self, when: datetime) -> Optional[tuple]:
        """summary.csv 를 새로 쓰고, 저장한 것 전부를 압축한다. 저장한 것이 없으면 None."""
        captures = self.captures()
        if not captures:
            return None
        summary = self.root / "summary.csv"
        # 엑셀에서도 읽히게 BOM 을 붙인다.
        with summary.open("w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=SUMMARY_FIELDS)
            writer.writeheader()
            for folder, meta in captures:
                writer.writerow(summary_row(folder.relative_to(self.root).as_posix(), meta))
        archive = self.root / f"real_test_{when.strftime('%Y%m%d_%H%M%S')}.zip"
        temp = archive.with_suffix(".zip.part")
        with zipfile.ZipFile(temp, "w") as z:
            z.write(summary, summary.name, compress_type=zipfile.ZIP_DEFLATED)
            for folder, _ in captures:
                for file in sorted(folder.iterdir()):
                    # PNG 는 이미 압축돼 있어 다시 압축하지 않는다.
                    method = zipfile.ZIP_STORED if file.suffix == ".png" else zipfile.ZIP_DEFLATED
                    z.write(file, file.relative_to(self.root).as_posix(), compress_type=method)
        temp.replace(archive)
        return summary, archive


SUMMARY_FIELDS = ("folder", "time", "free_mode", "fruit", "posture", "flipped", "resting_face", "hole_axis_board",
                  "cell", "board_detected", "rms_px", "depth_saved", "joints_saved",
                  "center_x_m", "center_y_m", "center_z_m", "axis_x", "axis_y", "axis_z",
                  "p1_name", "p1_u", "p1_v", "p2_name", "p2_u", "p2_v", "center_uncertainty_mm")


def summary_row(folder: str, meta: dict) -> dict:
    board = meta.get("board") or {}
    row = {key: meta.get(key) for key in ("time", "free_mode", "fruit", "posture", "flipped", "resting_face",
                                          "hole_axis_board", "cell", "depth_saved")}
    row.update(folder=folder, board_detected=board.get("detected"), rms_px=board.get("rms_px"),
               joints_saved=meta.get("joints") is not None)
    truth = meta.get("ground_truth")
    if truth:
        row.update(zip(("center_x_m", "center_y_m", "center_z_m"), truth["hole_center_camera_m"]))
        row.update(zip(("axis_x", "axis_y", "axis_z"), truth["hole_axis_camera"]))
        for i, entrance in enumerate(truth["entrances"], start=1):
            row.update({f"p{i}_name": entrance["name"], f"p{i}_u": entrance["pixel"][0],
                        f"p{i}_v": entrance["pixel"][1]})
        row["center_uncertainty_mm"] = truth["center_uncertainty_mm"]
    return row


# ---------------------------------------------------------------- 화면

def text(image, line: str, row: int, color=(255, 255, 255), scale: float = 0.65) -> None:
    org = (12, 28 + row * 28)
    cv2.putText(image, line, org, cv2.FONT_HERSHEY_SIMPLEX, scale, (0, 0, 0), 4, cv2.LINE_AA)
    cv2.putText(image, line, org, cv2.FONT_HERSHEY_SIMPLEX, scale, color, 2, cv2.LINE_AA)


def draw_scene(color: np.ndarray, info: CameraInfo, spec: BoardSpec, pose: Optional[BoardPose],
               selection: Selection, truth: Optional[dict], numbers: bool = True) -> np.ndarray:
    """원본 크기 영상에 보드 축, 칸 번호, 정답 점을 그린다."""
    image = color.copy()
    if pose is None:
        return image
    thick = max(1, image.shape[1] // 960)
    cv2.aruco.drawDetectedCornersCharuco(image, pose.corners.reshape(-1, 1, 2).astype(np.float32))
    cv2.drawFrameAxes(image, info.k, info.d, pose.rvec, pose.tvec, spec.square_mm * 3 / 1000.0, thick + 1)
    centers = np.array([spec.cell_center(i) for i in range(1, spec.cell_count + 1)])
    pixels = cv2.projectPoints(centers, pose.rvec, pose.tvec, info.k, info.d)[0].reshape(-1, 2)
    for i, (u, v) in enumerate(pixels if numbers else [], start=1):
        chosen = i == selection.cell and not selection.free
        cv2.putText(image, str(i), (int(u) - 6 * thick, int(v) + 4 * thick), cv2.FONT_HERSHEY_SIMPLEX,
                    0.4 * thick * (1.6 if chosen else 1.0), (0, 255, 255) if chosen else (0, 160, 255),
                    thick + 1 if chosen else thick, cv2.LINE_AA)
    if truth is not None:
        ends = [tuple(int(round(v)) for v in e["pixel"]) for e in truth["entrances"]]
        # 구멍 축: 두 입구를 지나 양쪽으로 더 긋는다 (노랑). 입구 사이는 자홍.
        a, b = (np.array(e["camera_m"]) for e in truth["entrances"])
        beyond = (a - b) / np.linalg.norm(a - b) * AXIS_EXTENSION_M
        axis, _ = cv2.projectPoints(np.array([a + beyond, b - beyond]), np.zeros(3), np.zeros(3), info.k, info.d)
        p, q = (tuple(int(round(v)) for v in point) for point in axis.reshape(-1, 2))
        cv2.line(image, p, q, (0, 255, 255), thick, cv2.LINE_AA)
        cv2.line(image, ends[0], ends[1], (255, 0, 255), thick + 1, cv2.LINE_AA)
        for point, entrance, bgr in zip(ends, truth["entrances"], ((0, 0, 255), (255, 0, 0))):
            cv2.circle(image, point, 4 * thick, bgr, -1 if entrance["faces_camera"] else thick, cv2.LINE_AA)
            cv2.putText(image, entrance["name"], (point[0] + 7 * thick, point[1] - 5 * thick),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5 * thick, bgr, thick, cv2.LINE_AA)
    return image


def draw_status(image: np.ndarray, selection: Selection, board_ok: bool, joints_ok: bool, note: str) -> None:
    fruit = f"{FRUIT_IDS.index(selection.fruit)} {selection.fruit}" if selection.fruit else "-"
    if selection.free:
        text(image, "FREE MODE (no ground truth)", 0, (0, 255, 255))
    else:
        posture = selection.posture or "-"
        if selection.posture == "upright" and selection.flipped:
            posture += " FLIPPED"
        if selection.posture == "lying":
            posture += f" axis={(selection.axis or '-').upper()} resting={selection.resting}"
        text(image, f"fruit: {fruit}   posture: {posture}   cell: {selection.cell or '-'}", 0)
    row = 1
    if selection.cell_input is not None:
        text(image, f"cell number: {selection.cell_input}_  (Enter / Esc)", row, (0, 255, 255))
        row += 1
    elif selection.missing():
        text(image, "select: " + ", ".join(selection.missing()), row, (0, 200, 255))
        row += 1
    if not board_ok:
        text(image, "BOARD NOT DETECTED", row, (0, 0, 255), 1.0)
        row += 1
    if not joints_ok:
        text(image, "NO JOINT STATES", row, (0, 0, 255))
        row += 1
    for line in (note, selection.message):
        if line:
            text(image, line, row, (0, 255, 0) if line.startswith("saved") else (0, 220, 255))
            row += 1


def progress_panel(progress: dict, width: int, selected: Optional[str]) -> np.ndarray:
    """미리보기 아래에 붙이는 과일별 장수 표. 목표를 채운 과일은 초록."""
    panel = np.full((92, width, 3), 30, np.uint8)
    column = width // 5
    scale = min(0.45, width / 2800)
    done = 0
    for i, fruit in enumerate(FRUIT_IDS):
        row, col = divmod(i, 5)
        got = progress["fruits"][fruit]
        complete = all(got[p] >= n for p, n in GOAL.items())
        done += sum(min(got[p], n) for p, n in GOAL.items())
        color = (0, 220, 0) if complete else (230, 230, 230)
        if fruit == selected:
            cv2.rectangle(panel, (col * column + 3, row * 28 + 6), ((col + 1) * column - 3, row * 28 + 32),
                          (0, 200, 255), 1)
        line = f"{i} {fruit}  U {got['upright']}/{GOAL['upright']}  L {got['lying']}/{GOAL['lying']}"
        cv2.putText(panel, line, (col * column + 8, row * 28 + 25), cv2.FONT_HERSHEY_SIMPLEX, scale, color, 1,
                    cv2.LINE_AA)
    total = len(FRUIT_IDS) * sum(GOAL.values())
    cv2.putText(panel, f"goal {done}/{total}   free {progress['free']}", (8, 80), cv2.FONT_HERSHEY_SIMPLEX, 0.55,
                (0, 220, 0) if done == total else (0, 220, 255), 1, cv2.LINE_AA)
    return panel


# ---------------------------------------------------------------- 앱

@dataclass
class App:
    """화면·ROS 없이 시험할 수 있는 본체. source 는 latest() -> (Frame, CameraInfo, Joints) 를 준다."""
    source: object
    blocks: BlockLibrary
    spec: BoardSpec
    detector: BoardDetector
    store: CaptureStore
    allow_no_joints: bool = False
    view_width: int = 1280
    motion_limit: float = MOTION_MAX_FRACTION
    selection: Selection = field(default_factory=Selection)
    window: Optional[StabilityWindow] = None
    note: str = ""
    _pending: Optional[Selection] = None
    _detected: tuple = (None, None)

    def __post_init__(self):
        self.progress = self.store.progress()

    def key(self, code: int) -> bool:
        """False 를 돌려주면 끝낸다."""
        if self.window is not None:     # 찍는 1초 동안에는 선택이 바뀌지 않게 한다
            return not (0 <= code < 128 and chr(code).lower() == "q")
        self.selection.message = ""
        action = self.selection.handle(code, self.spec.cell_count)
        if action == "quit":
            return False
        if action == "undo":
            moved = self.store.undo()
            self.note = f"cancelled: {moved.name}" if moved else "nothing to cancel"
            self.progress = self.store.progress()
        elif action == "capture":
            missing = self.selection.missing()
            if missing:
                self.note = "not saved, select: " + ", ".join(missing)
            else:
                self.window = StabilityWindow(motion_limit=self.motion_limit)
                self._pending = Selection(**vars(self.selection))
                self.note = "hold still..."
        return True

    def pose_for(self, frame: Frame, info: CameraInfo) -> Optional[BoardPose]:
        if self._detected[0] != frame.stamp:
            self._detected = (frame.stamp, self.detector.detect(frame.color, info.k, info.d))
        return self._detected[1]

    def truth_for(self, selection: Selection, frame: Frame, info: CameraInfo, pose: Optional[BoardPose]):
        if selection.free or pose is None or selection.missing():
            return None
        size = (frame.color.shape[1], frame.color.shape[0])
        return hole_ground_truth(self.blocks.get(selection.fruit), selection, self.spec, pose, info.k, info.d, size)

    def step(self, now: float) -> Optional[np.ndarray]:
        """한 번 갱신하고 미리보기 그림을 돌려준다. 영상이 아직 없으면 None."""
        frame, info, joints = self.source.latest()
        if frame is None or info is None:
            return None
        if self.window is not None and self.window.add(now, frame, joints):
            self._finish(info, now)
        if (info.width, info.height) != (frame.color.shape[1], frame.color.shape[0]):
            image = frame.color.copy()
            text(image, "camera_info size does not match image", 0, (0, 0, 255))
            return image
        pose = self.pose_for(frame, info)
        truth = self.truth_for(self.selection, frame, info, pose)
        image = draw_scene(frame.color, info, self.spec, pose, self.selection, truth)
        size = (self.view_width, round(self.view_width * image.shape[0] / image.shape[1]))
        view = cv2.resize(image, size, interpolation=cv2.INTER_AREA)
        joints_ok = joints is not None and now - joints.received <= MAX_FRAME_AGE_S
        note = self.note
        if now - frame.received > MAX_FRAME_AGE_S:
            note = "CAMERA STOPPED (old frame)"
        draw_status(view, self.selection, pose is not None, joints_ok, note)
        selected = None if self.selection.free else self.selection.fruit
        return np.vstack([view, progress_panel(self.progress, view.shape[1], selected)])

    def _finish(self, info: CameraInfo, now: float) -> None:
        window, selection, self.window = self.window, self._pending, None
        if window.problem:
            self.note = "not saved: " + window.problem
            return
        if not window.joints and not self.allow_no_joints:
            self.note = "not saved: no joint states (--allow-no-joints)"
            return
        frame = window.frames[-1]
        if (info.width, info.height) != (frame.color.shape[1], frame.color.shape[0]):
            self.note = "not saved: camera_info size does not match image"
            return
        pose = self.detector.detect(frame.color, info.k, info.d)
        if pose is None and not selection.free:
            self.note = "not saved: board not detected"
            return
        truth = self.truth_for(selection, frame, info, pose)
        when = datetime.now().astimezone()
        meta = self._meta(when, selection, frame, info, window, pose, truth)
        check = None if truth is None else draw_scene(frame.color, info, self.spec, pose, selection, truth,
                                                          numbers=False)
        label = "free" if selection.free else f"{selection.fruit}_{selection.posture}"
        path = self.store.save(when, label, frame.color, frame.depth, meta, check)
        self.note = f"saved {path.name}" + ("" if frame.depth is not None else " (no depth)")
        self.progress = self.store.progress()

    def _meta(self, when, selection, frame, info, window, pose, truth) -> dict:
        free, lying = selection.free, selection.posture == "lying"
        joints = window.joints[-1] if window.joints else None
        return {
            "time": when.isoformat(timespec="milliseconds"),
            "image_stamp": frame.stamp,
            "free_mode": free,
            "fruit": None if free else selection.fruit,
            "posture": None if free else selection.posture,
            "flipped": None if free or lying else selection.flipped,
            "resting_face": selection.resting if lying and not free else None,
            "hole_axis_board": None if free else (selection.axis if lying else "up"),
            "cell": None if free else selection.cell,
            "joints": None if joints is None else {
                "names": list(joints.names), "position_rad": [float(v) for v in joints.position],
                "stamp": joints.stamp},
            "camera_info": {"width": info.width, "height": info.height, "k": info.k.ravel().tolist(),
                            "d": info.d.ravel().tolist(), "distortion_model": info.model, "frame_id": info.frame_id},
            "board": {
                "spec": vars(self.spec).copy(),
                "detected": pose is not None,
                "rvec": None if pose is None else pose.rvec.tolist(),
                "tvec_m": None if pose is None else pose.tvec.tolist(),
                "rms_px": None if pose is None else pose.rms_px,
                "corner_count": 0 if pose is None else int(len(pose.ids)),
                "up_in_board": None if pose is None else pose.up_in_board.tolist()},
            "ground_truth": truth,
            "stability": {"seconds": window.seconds, "frames": len(window.frames),
                          "max_motion_fraction": window.motion},
            "depth_saved": frame.depth is not None,
            "source": getattr(self.source, "description", {}),
        }


# ---------------------------------------------------------------- ROS

def decode_image(msg) -> np.ndarray:
    """sensor_msgs/Image -> 컬러는 BGR, 깊이는 uint16."""
    if msg.encoding in ("rgb8", "bgr8"):
        a = np.frombuffer(msg.data, np.uint8).reshape(msg.height, msg.step)[:, :msg.width * 3]
        a = a.reshape(msg.height, msg.width, 3)
        return a[..., ::-1].copy() if msg.encoding == "rgb8" else a.copy()
    if msg.encoding in ("16UC1", "mono16"):
        dtype = np.dtype(">u2" if msg.is_bigendian else "<u2")
        a = np.frombuffer(msg.data, dtype).reshape(msg.height, msg.step // 2)[:, :msg.width]
        return a.astype(np.uint16)
    raise ValueError(f"지원하지 않는 영상 형식: {msg.encoding}")


class RosSource:
    """도메인마다 rclpy 컨텍스트를 따로 만들어 구독한다. 아무것도 발행하지 않는다."""

    def __init__(self, args):
        import rclpy
        from rclpy.executors import SingleThreadedExecutor
        self._rclpy, self._executor_type = rclpy, SingleThreadedExecutor
        self._lock = threading.Lock()
        self._nodes: dict = {}
        self._color: Optional[Frame] = None
        self._depths: list = []
        self._info: Optional[CameraInfo] = None
        self._joints: Optional[Joints] = None
        self._stop = threading.Event()
        self._threads: list = []

        color_topic = args.color_topic + ("/compressed" if args.compressed else "")
        depth_topic = args.depth_topic + ("/compressedDepth" if args.compressed else "")
        camera_domain = self._find("camera", color_topic, args.camera_domain, args.domains)
        if camera_domain is None:
            self.close()
            raise SystemExit(f"{color_topic} 를 내보내는 도메인이 없습니다. 카메라 노드, --camera-domain, "
                             "ROS_LOCALHOST_ONLY=0, --compressed 여부를 확인하세요.")
        joint_domain = self._find("joint", args.joint_topic, args.joint_domain, args.domains)
        if joint_domain is None:
            print(f"경고: {args.joint_topic} 를 내보내는 도메인을 못 찾았습니다. "
                  f"도메인 {camera_domain} 에서 기다립니다 (fr5_bridge 를 확인하세요).")
        self.description = {"camera_domain": camera_domain,
                            "joint_domain": camera_domain if joint_domain is None else joint_domain,
                            "color_topic": color_topic, "depth_topic": depth_topic,
                            "joint_topic": args.joint_topic, "compressed": args.compressed}
        print(f"카메라 도메인 {camera_domain}, 관절 도메인 {joint_domain}")
        self._subscribe(camera_domain, camera_domain if joint_domain is None else joint_domain,
                        color_topic, depth_topic, args)
        for domain, (context, node) in self._nodes.items():
            executor = self._executor_type(context=context)
            executor.add_node(node)
            thread = threading.Thread(target=self._spin, args=(executor, context), daemon=True)
            thread.start()
            self._threads.append(thread)

    def _spin(self, executor, context) -> None:
        reported = set()
        while context.ok() and not self._stop.is_set():
            try:
                executor.spin_once(timeout_sec=0.1)
            except Exception as error:      # 깨진 한 장 때문에 수신이 조용히 멈추지 않게 한다
                if not context.ok():
                    break
                if str(error) not in reported:
                    reported.add(str(error))
                    print(f"수신 오류: {error}")

    def _node(self, domain: int):
        if domain not in self._nodes:
            from rclpy.context import Context
            context = Context()
            self._rclpy.init(context=context, domain_id=domain)
            self._nodes[domain] = (context, self._rclpy.create_node("real_test_capture", context=context))
        return self._nodes[domain][1]

    def _find(self, label: str, topic: str, fixed: Optional[int], candidates: list) -> Optional[int]:
        domains = [fixed] if fixed is not None else candidates
        found = []
        for domain in domains:
            node = self._node(domain)
            deadline = time.monotonic() + 3.0
            while time.monotonic() < deadline and node.count_publishers(topic) == 0:
                time.sleep(0.2)
            count = node.count_publishers(topic)
            print(f"[{label}] 도메인 {domain}: {topic} 발행자 {count}")
            if count:
                found.append(domain)
        if len(found) > 1:
            print(f"[{label}] 여러 도메인에 있어 {found[0]} 을 씁니다 (바꾸려면 --{label}-domain)")
        return found[0] if found else None

    def _subscribe(self, camera: int, joint: int, color_topic: str, depth_topic: str, args) -> None:
        from sensor_msgs.msg import CameraInfo as InfoMsg, CompressedImage, Image, JointState
        image_type = CompressedImage if args.compressed else Image
        for domain, kind, topic, callback in ((camera, image_type, color_topic, self._on_color),
                                              (camera, image_type, depth_topic, self._on_depth),
                                              (camera, InfoMsg, args.info_topic, self._on_info),
                                              (joint, JointState, args.joint_topic, self._on_joints)):
            node = self._node(domain)
            node.create_subscription(kind, topic, callback, self._qos(node, topic))

    @staticmethod
    def _qos(node, topic: str):
        """발행자가 모두 reliable 이면 reliable 로 받는다 (큰 원본 영상은 best effort 면 네트워크에서 잘 빠진다)."""
        from rclpy.qos import QoSProfile, ReliabilityPolicy, qos_profile_sensor_data
        publishers = node.get_publishers_info_by_topic(topic)
        if publishers and all(p.qos_profile.reliability == ReliabilityPolicy.RELIABLE for p in publishers):
            return QoSProfile(depth=1)
        return qos_profile_sensor_data

    @staticmethod
    def _stamp(msg) -> float:
        return msg.header.stamp.sec + msg.header.stamp.nanosec * 1e-9

    def _on_color(self, msg) -> None:
        if hasattr(msg, "format"):
            image = cv2.imdecode(np.frombuffer(msg.data, np.uint8), cv2.IMREAD_COLOR)
        else:
            image = decode_image(msg)
        with self._lock:
            self._color = Frame(image, self._stamp(msg), time.monotonic())

    def _on_depth(self, msg) -> None:
        if hasattr(msg, "format"):
            if not msg.format.startswith("16UC1"):
                return
            # compressed_depth_image_transport 는 PNG 앞에 12 바이트 머리말을 붙인다
            image = cv2.imdecode(np.frombuffer(msg.data, np.uint8, offset=12), cv2.IMREAD_UNCHANGED)
        else:
            image = decode_image(msg)
        with self._lock:
            self._depths = [*self._depths[-14:], (self._stamp(msg), image)]

    def _on_info(self, msg) -> None:
        info = CameraInfo(msg.width, msg.height, np.array(msg.k, float).reshape(3, 3), np.array(msg.d, float),
                          msg.distortion_model, msg.header.frame_id)
        with self._lock:
            self._info = info

    def _on_joints(self, msg) -> None:
        with self._lock:
            self._joints = Joints(list(msg.name), list(msg.position), self._stamp(msg), time.monotonic())

    def latest(self):
        with self._lock:
            frame, info, joints, depths = self._color, self._info, self._joints, list(self._depths)
        if frame is not None and depths:
            stamp, depth = min(depths, key=lambda item: abs(item[0] - frame.stamp))
            if abs(stamp - frame.stamp) <= MAX_DEPTH_SKEW_S and depth.shape == frame.color.shape[:2]:
                frame = Frame(frame.color, frame.stamp, frame.received, depth)
        return frame, info, joints

    def close(self) -> None:
        self._stop.set()
        for thread in self._threads:
            thread.join(timeout=1.0)
        for context, node in self._nodes.values():
            if context.ok():
                self._rclpy.shutdown(context=context)


# ---------------------------------------------------------------- 실행

def check_streams(source, detector: BoardDetector, seconds: float = 5.0, clock=time.monotonic,
                  sleep=time.sleep) -> bool:
    """seconds 동안 받아 보고 무엇이 들어오는지 출력한다. 저장에 필요한 것이 다 있으면 True."""
    colors, depths, joint_stamps = set(), set(), set()
    frame = info = joints = None
    end = clock() + seconds
    while clock() < end:
        new_frame, new_info, new_joints = source.latest()
        info = new_info or info
        if new_frame is not None:
            frame = new_frame
            colors.add(new_frame.stamp)
            if new_frame.depth is not None:
                depths.add(new_frame.stamp)
        if new_joints is not None:
            joints = new_joints
            joint_stamps.add(new_joints.stamp)
        sleep(0.01)

    def report(ok: bool, name: str, detail: str) -> bool:
        print(f"[{'OK' if ok else '없음'}] {name}: {detail}")
        return ok

    results = [report(len(colors) >= 2, "컬러 영상", "받지 못함" if frame is None else
                      f"{frame.color.shape[1]}x{frame.color.shape[0]}, 약 {len(colors) / seconds:.1f} Hz")]
    matches = info is not None and frame is not None and (info.width, info.height) == frame.color.shape[1::-1]
    results.append(report(matches, "camera_info", "받지 못함" if info is None else
                          f"{info.width}x{info.height}" + ("" if matches else " (영상 크기와 다르거나 영상 없음)")))
    report(bool(depths), "깊이 영상 (없어도 저장됨)",
           f"약 {len(depths) / seconds:.1f} Hz" if depths else "컬러와 시각·크기가 맞는 깊이를 받지 못함")
    results.append(report(len(joint_stamps) >= 2, "관절값", "받지 못함" if joints is None else
                          f"약 {len(joint_stamps) / seconds:.1f} Hz, " +
                          ", ".join(f"{n}={math.degrees(v):.1f}°" for n, v in zip(joints.names, joints.position))))
    if matches:
        pose = detector.detect(frame.color, info.k, info.d)
        results.append(report(pose is not None, "ChArUco 보드", "검출 안 됨" if pose is None else
                              f"모서리 {len(pose.ids)}개, 재투영 {pose.rms_px:.2f} px, "
                              f"거리 {np.linalg.norm(pose.tvec) * 1000:.0f} mm"))
    return all(results)


def parse_args(argv=None):
    env = os.environ.get
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--check", action="store_true", help="토픽과 보드 검출만 확인하고 끝낸다 (저장 안 함)")
    p.add_argument("--view-width", type=int, default=1280, help="미리보기 창 폭 [px]")
    p.add_argument("--out", type=Path, default=REPO / "data/real_test")
    p.add_argument("--color-topic", default=env("FR5_COLOR_TOPIC") or "/camera/camera/color/image_raw")
    p.add_argument("--depth-topic",
                   default=env("FR5_DEPTH_TOPIC") or "/camera/camera/aligned_depth_to_color/image_raw")
    p.add_argument("--info-topic", default=env("FR5_CAMERA_INFO_TOPIC") or "/camera/camera/color/camera_info")
    p.add_argument("--joint-topic", default="/fr5/joint_states")
    p.add_argument("--compressed", action="store_true", default=env("FR5_COMPRESSED") == "1")
    p.add_argument("--camera-domain", type=int, help="지정하지 않으면 --domains 에서 찾는다")
    p.add_argument("--joint-domain", type=int, help="지정하지 않으면 --domains 에서 찾는다")
    p.add_argument("--domains", type=int, nargs="+", help="찾아볼 ROS 도메인 (기본 87 1 0 과 ROS_DOMAIN_ID)")
    p.add_argument("--allow-no-joints", action="store_true", help="관절값 없이도 저장한다")
    p.add_argument("--motion-limit", type=float, default=MOTION_MAX_FRACTION,
                   help="움직임으로 보는 픽셀 비율. 손이 없는데 저장이 거절되면 키운다")
    p.add_argument("--squares", type=int, nargs=2, default=(6, 9), metavar=("X", "Y"))
    p.add_argument("--square-mm", type=float, default=25.0, help="인쇄한 보드의 칸 한 변을 자로 잰 값")
    p.add_argument("--marker-mm", type=float, default=18.0)
    args = p.parse_args(argv)
    if args.domains is None:
        extra = [int(env("ROS_DOMAIN_ID"))] if env("ROS_DOMAIN_ID") else []
        args.domains = list(dict.fromkeys([87, 1, 0, *extra]))
    return args


def main() -> int:
    args = parse_args()
    spec = BoardSpec(args.squares[0], args.squares[1], args.square_mm, args.marker_mm)
    blocks, detector = BlockLibrary(), BoardDetector(spec)
    for fruit in FRUIT_IDS:     # 모형 파일 문제는 찍기 전에 알아야 한다
        blocks.get(fruit)
    source = RosSource(args)
    if args.check:
        try:
            ready = check_streams(source, detector)
        finally:
            source.close()
        print("준비됨" if ready else "준비 안 됨: 위의 '없음' 항목을 확인하세요")
        return 0 if ready else 1
    store = CaptureStore(args.out)
    app = App(source, blocks, spec, detector, store, args.allow_no_joints, args.view_width, args.motion_limit)
    title = "real test capture (q: quit)"
    cv2.namedWindow(title, cv2.WINDOW_AUTOSIZE)
    waiting = np.zeros((360, 1280, 3), np.uint8)
    text(waiting, "waiting for color image and camera_info...", 5)
    try:
        while True:
            view = app.step(time.monotonic())
            cv2.imshow(title, waiting if view is None else view)
            code = cv2.waitKeyEx(30)
            if code != -1 and not app.key(code):
                break
    except KeyboardInterrupt:
        pass
    finally:
        cv2.destroyAllWindows()
        source.close()
        made = store.export(datetime.now())
        print("저장한 사진이 없어 요약을 만들지 않았습니다" if made is None else
              f"요약: {made[0]}\n압축: {made[1]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
