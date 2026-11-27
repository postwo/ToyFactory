#!/usr/bin/env python3
"""사진마다 카메라 자세를 바로잡는다: 작업박스 바닥(기울기·높이)과 박스 벽(수직축 회전·x·y).

왜 필요한가 (2026-11-26 확인):
  손목 카메라 마운트가 팔을 손으로 끌거나 평소에 움직이기만 해도 조금씩 돈다. 하루 사이에 재료 좌표가
  36~38 mm 틀어졌고, 손으로 끌지 않았는데도 10 mm 밀린 적이 있다. 한 번 구한 handeye.json 을 계속 쓰면 못 집는다.

방법:
  1. 바닥: find_items 와 같은 방법(골판지 픽셀의 3D 점에 RANSAC 평면)으로 바닥을 찾고, 그 평면이 수평(z 축과 수직)이고
     높이가 FLOOR_Z 가 되도록 카메라를 카메라 중심 기준으로 돌리고 위아래로 옮긴다. → 기울기 2축 + 높이.
  2. 박스 벽: 골판지 영역(재료 구멍은 메움)의 경계를 1 의 바닥 위로 옮긴 뒤 RANSAC 으로 긴 직선(벽)만 남긴다.
     기준 벽선(box_ref.json)에 맞추는 수직축 회전·x·y 를 구한다. → 나머지 3축.
     벽이 조금밖에 안 보이는 사진(가까이 다가간 관찰 자세)에서는 벽 맞춤을 쓰지 않는다 (2026-11-26: 반대편 벽에 잘못 맞음).
  확인 (2026-11-26, 정답 위치를 손으로 맞춘 포도·블루베리): scan 사진 오차 0.2~3 mm (하루 사이 카메라가 돈 사진 포함),
  관찰 자세는 바닥만 써서 3.7 mm.

기준 만들기·확인 (handeye.json 이 맞는 상태의 scan_workbox 사진으로 한 번):
  python3 kitting/box_correct.py make-ref results/kitting/workbox_05.npz      # → kitting/box_ref.json
  python3 kitting/box_correct.py check results/kitting/workbox_04.npz ...      # 사진별 보정량 출력
"""
import json
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional, Tuple

import cv2
import numpy as np
from scipy.optimize import least_squares

HERE = Path(__file__).resolve().parent
VISION = HERE.parent
sys.path.insert(0, str(VISION))
sys.path.insert(0, str(HERE))

import find_items as F  # noqa: E402
from handeye import HandEye, rpy_to_matrix  # noqa: E402

REF_PATH = HERE / "box_ref.json"
FLOOR_Z = -72.0             # 작업박스 바닥 z [mm] (손가락 끝을 바닥에 대 본 값, FR5_TRAY_FLOOR_Z 와 같음)
LINE_MIN_LEN_MM = 120.0     # 이보다 짧은 직선은 벽이 아니다 (재료 옆면·손가락 그림자)
LINE_MIN_PTS = 120
LINE_TOL_MM = 2.5
LINE_ANGLE_TOL_DEG = 8.0    # 벽은 박스 축과 평행/수직이어야 한다
MAX_WALL_ROT_DEG = 8.0      # 벽 맞춤 결과가 이보다 크면 잘못 맞은 것으로 보고 쓰지 않는다
MAX_WALL_SHIFT_MM = 50.0


@dataclass
class CameraPose:
    """카메라 자세 (로봇 좌표): 점 p_cam 은 로봇 좌표로 R @ p_cam + p."""
    R: np.ndarray
    p: np.ndarray
    k: dict

    @classmethod
    def from_handeye(cls, he: HandEye, tcp_xyz, tcp_rpy) -> "CameraPose":
        r_bt = rpy_to_matrix(*tcp_rpy)
        return cls(r_bt @ he.r_tc, np.asarray(tcp_xyz, float) + r_bt @ he.t_c, he.k)

    def to_handeye(self, tcp_xyz, tcp_rpy) -> HandEye:
        """이 카메라 자세를 손-눈(TCP 기준)으로. 다른 팔 자세로 가져갈 때 쓴다."""
        r_bt = rpy_to_matrix(*tcp_rpy)
        return HandEye(r_bt.T @ self.R, r_bt.T @ (self.p - np.asarray(tcp_xyz, float)), self.k)

    def ray(self, u: float, v: float) -> np.ndarray:
        return self.R @ np.array([(u - self.k["cx"]) / self.k["fx"], (v - self.k["cy"]) / self.k["fy"], 1.0])

    def point_at_z(self, u: float, v: float, z: float) -> np.ndarray:
        """픽셀 (u, v) 의 시선이 높이 z 평면과 만나는 로봇 좌표 점."""
        r = self.ray(u, v)
        return self.p + (z - self.p[2]) / r[2] * r

    def project(self, xyz) -> Tuple[float, float]:
        pc = self.R.T @ (np.asarray(xyz, float) - self.p)
        return (self.k["fx"] * pc[0] / pc[2] + self.k["cx"], self.k["fy"] * pc[1] / pc[2] + self.k["cy"])


@dataclass
class Correction:
    cam: CameraPose
    tilt_deg: float = 0.0                 # 바닥으로 고친 기울기
    dz_mm: float = 0.0                    # 바닥으로 고친 높이
    walls_used: bool = False
    wall_rot_deg: float = 0.0
    wall_shift_mm: Tuple[float, float] = (0.0, 0.0)
    wall_lines: int = 0
    notes: List[str] = field(default_factory=list)

    def summary(self) -> dict:
        return {"tilt_deg": round(self.tilt_deg, 2), "dz_mm": round(self.dz_mm, 1), "walls_used": self.walls_used,
                "wall_rot_deg": round(self.wall_rot_deg, 2),
                "wall_shift_mm": [round(float(v), 1) for v in self.wall_shift_mm],
                "wall_lines": self.wall_lines, "notes": self.notes}


# ---------------------------------------------------------------- 바닥
def floor_plane(bgr: np.ndarray, depth: np.ndarray, k: dict) -> Tuple[np.ndarray, float]:
    """골판지 바닥 평면 (카메라 좌표, n·p + d = 0, n 단위, 카메라 쪽 양수). find_items.detect 와 같은 방법."""
    step = F.STEP
    small = cv2.resize(bgr, (bgr.shape[1] // step, bgr.shape[0] // step), interpolation=cv2.INTER_AREA)
    dsmall = depth[step // 2::step, step // 2::step][:small.shape[0], :small.shape[1]]
    pts = F.camera_points(dsmall, k, step)
    valid = np.isfinite(pts[..., 2])
    board = F.cardboard_mask(small) > 0
    board_pts = pts[board & valid]
    if len(board_pts) < 500:
        raise RuntimeError("골판지(작업박스 바닥)가 거의 안 보입니다.")
    return F.fit_plane(board_pts[:: max(1, len(board_pts) // 20000)])


def level(cam: CameraPose, n_c: np.ndarray, d: float) -> Tuple[CameraPose, float, float]:
    """바닥 평면이 수평이고 높이 FLOOR_Z 가 되도록 카메라를 고친다 (카메라 중심 기준 회전 + 위아래 이동)."""
    n = cam.R @ n_c                       # 바닥 법선 (로봇 좌표). 카메라 쪽(위)을 향한다
    if n[2] < 0:
        n = -n
    v = np.cross(n, [0.0, 0.0, 1.0])
    s = np.linalg.norm(v)
    if s > 1e-9:
        kx = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
        rc = np.eye(3) + kx + kx @ kx * ((1 - n[2]) / s ** 2)
    else:
        rc = np.eye(3)
    p = cam.p.copy()
    new_z = FLOOR_Z + abs(d)              # 카메라에서 바닥까지 거리 = |d|
    dz = new_z - p[2]
    p[2] = new_z
    tilt = float(np.degrees(np.arccos(min(1.0, n[2]))))
    return CameraPose(rc @ cam.R, p, cam.k), tilt, float(dz)


# ---------------------------------------------------------------- 벽
def wall_edge_px(bgr: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """작업박스 바닥(골판지, 재료 자리는 메움)의 경계 픽셀."""
    m = (F.cardboard_mask(bgr) > 0).astype(np.uint8)
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (25, 25)))
    num, lab, st, _ = cv2.connectedComponentsWithStats(m)
    if num < 2:
        return np.array([], int), np.array([], int)
    m = (lab == 1 + np.argmax(st[1:, cv2.CC_STAT_AREA])).astype(np.uint8)
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (61, 61)))
    edge = m - cv2.erode(m, np.ones((3, 3), np.uint8))
    edge[:8] = 0
    edge[-8:] = 0
    edge[:, :8] = 0
    edge[:, -8:] = 0
    vs, us = np.nonzero(edge)
    return us, vs


def floor_xy(cam: CameraPose, us: np.ndarray, vs: np.ndarray) -> np.ndarray:
    k = cam.k
    rays = (cam.R @ np.c_[(us - k["cx"]) / k["fx"], (vs - k["cy"]) / k["fy"], np.ones(len(us))].T).T
    s = (FLOOR_Z - cam.p[2]) / rays[:, 2]
    return (cam.p + s[:, None] * rays)[:, :2]


def ransac_lines(xy: np.ndarray, max_lines: int = 5, seed: int = 0) -> List[dict]:
    rng = np.random.default_rng(seed)
    pts = xy.copy()
    lines = []
    for _ in range(max_lines):
        if len(pts) < LINE_MIN_PTS:
            break
        best = None
        for _ in range(800):
            i, j = rng.choice(len(pts), 2, replace=False)
            dvec = pts[j] - pts[i]
            length = np.linalg.norm(dvec)
            if length < 30:
                continue
            n = np.array([-dvec[1], dvec[0]]) / length
            inl = np.abs((pts - pts[i]) @ n) < LINE_TOL_MM
            if best is None or inl.sum() > best.sum():
                best = inl
        if best is None or best.sum() < LINE_MIN_PTS:
            break
        P = pts[best]
        mu = P.mean(0)
        dvec = np.linalg.svd(P - mu)[2][0]
        t = (P - mu) @ dvec
        if t.max() - t.min() >= LINE_MIN_LEN_MM:
            n = np.array([-dvec[1], dvec[0]])
            lines.append({"d": dvec, "n": n, "c": float(n @ mu), "mu": mu, "len": float(t.max() - t.min()), "pts": P})
        pts = pts[~best]
    return lines


def axis_angle(lines: List[dict]) -> Optional[float]:
    """박스 축 방향 (0~90도). 가장 긴 직선 기준."""
    if not lines:
        return None
    L = max(lines, key=lambda x: x["len"])
    return float(np.degrees(np.arctan2(L["d"][1], L["d"][0])) % 90.0)


def keep_box_lines(lines: List[dict], axis_deg: float) -> List[dict]:
    out = []
    for L in lines:
        a = np.degrees(np.arctan2(L["d"][1], L["d"][0])) % 90.0
        diff = min(abs(a - axis_deg), 90.0 - abs(a - axis_deg))
        if diff <= LINE_ANGLE_TOL_DEG:
            out.append(L)
    return out


def load_ref(path: Path = REF_PATH) -> dict:
    d = json.loads(Path(path).read_text())
    for L in d["lines"]:
        L["d"] = np.array(L["d"], float)
        L["n"] = np.array(L["n"], float)
    return d


def align_walls(ref: dict, cur: List[dict]) -> Tuple[np.ndarray, np.ndarray, int]:
    """현재 벽선 점들을 기준 벽선에 맞추는 (회전 rad, tx, ty) 와 회전 중심. 맞춘 기준선 개수도 돌려준다."""
    c0 = np.vstack([L["pts"] for L in cur]).mean(0)

    def assign(th):
        R = _rot2(th[0])
        pairs = []
        for L in cur:
            d = R @ L["d"]
            mu = (L["mu"] - c0) @ R.T + c0 + th[1:]
            cand = [r for r in ref["lines"] if abs(r["d"] @ d) > np.cos(np.radians(LINE_ANGLE_TOL_DEG))]
            if cand:
                pairs.append((L, min(cand, key=lambda r: abs(r["n"] @ mu - r["c"]))))
        return pairs

    def res(th, pairs):
        R = _rot2(th[0])
        out = [np.array([th[0] * 0.5, th[1] * 0.002, th[2] * 0.002])]        # 아주 약한 0 쪽 당김 (한 방향 벽만 보일 때)
        for L, r in pairs:
            P = (L["pts"] - c0) @ R.T + c0 + th[1:]
            out.append(np.clip(P @ r["n"] - r["c"], -30, 30) / np.sqrt(len(P)))
        return np.concatenate(out)

    th = np.zeros(3)
    pairs = []
    for _ in range(3):                    # 짝 찾기 ↔ 맞추기 반복
        pairs = assign(th)
        if not pairs:
            break
        th = least_squares(res, th, args=(pairs,), loss="soft_l1", f_scale=1.0).x
    used = len({id(r) for _, r in pairs})
    return th, c0, used


def _rot2(a: float) -> np.ndarray:
    return np.array([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]])


def apply_wall(cam: CameraPose, th: np.ndarray, c0: np.ndarray) -> CameraPose:
    a = th[0]
    rz = np.array([[np.cos(a), -np.sin(a), 0], [np.sin(a), np.cos(a), 0], [0, 0, 1]])
    p = cam.p.copy()
    p[:2] = (cam.p[:2] - c0) @ _rot2(a).T + c0 + th[1:]
    return CameraPose(rz @ cam.R, p, cam.k)


# ---------------------------------------------------------------- 한 번에
def correct(bgr: np.ndarray, depth: np.ndarray, cam: CameraPose, ref: Optional[dict], use_walls: bool = True) -> Correction:
    n_c, d = floor_plane(bgr, depth, cam.k)
    lev, tilt, dz = level(cam, n_c, d)
    out = Correction(cam=lev, tilt_deg=tilt, dz_mm=dz)
    if not use_walls or ref is None:
        out.notes.append("벽 맞춤 안 함")
        return out
    us, vs = wall_edge_px(bgr)
    lines = keep_box_lines(ransac_lines(floor_xy(lev, us, vs)), ref["axis_deg"])
    out.wall_lines = len(lines)
    if not lines:
        out.notes.append("벽선을 못 찾음: 바닥만 고침")
        return out
    th, c0, used = align_walls(ref, lines)
    dirs = {round(abs(L["d"][0])) for L in lines}       # 1: x 방향 벽, 0: y 방향 벽 (대략)
    if abs(np.degrees(th[0])) > MAX_WALL_ROT_DEG or np.hypot(*th[1:]) > MAX_WALL_SHIFT_MM:
        out.notes.append(f"벽 맞춤 결과가 너무 큼(회전 {np.degrees(th[0]):.1f}°, 이동 {np.hypot(*th[1:]):.0f} mm): 쓰지 않음")
        return out
    if used < 2 or len(dirs) < 2:
        out.notes.append(f"벽이 한 방향만 보임(맞춘 기준선 {used}개): 벽 맞춤은 참고로만, 바닥만 고침")
        return out
    out.cam = apply_wall(lev, th, c0)
    out.walls_used = True
    out.wall_rot_deg = float(np.degrees(th[0]))
    out.wall_shift_mm = (float(th[1]), float(th[2]))
    return out


def make_ref(bgr, depth, cam: CameraPose, src: str) -> dict:
    n_c, d = floor_plane(bgr, depth, cam.k)
    lev, tilt, dz = level(cam, n_c, d)
    us, vs = wall_edge_px(bgr)
    lines = ransac_lines(floor_xy(lev, us, vs))
    axis = axis_angle(lines)
    lines = keep_box_lines(lines, axis)
    ref = {"note": f"{src} 에서 만듦 ({time.strftime('%Y-%m-%d %H:%M')}). 바닥 기울기 {tilt:.2f}°, 높이 {dz:+.1f} mm 고친 뒤의 벽선.",
           "floor_z": FLOOR_Z, "axis_deg": axis,
           "lines": [{"d": L["d"].round(5).tolist(), "n": L["n"].round(5).tolist(), "c": round(L["c"], 2),
                      "mu": L["mu"].round(1).tolist(), "len": round(L["len"], 1)} for L in lines]}
    return ref


def load_npz(path: Path, settings=None):
    """npz 의 컬러·깊이·TCP. TCP 가 없으면(find_items capture) 저장된 자세 이름의 TCP."""
    z = np.load(path)
    if "tcp_xyz" in z:
        return z["color"], z["depth"], list(z["tcp_xyz"]), list(z["tcp_rpy"])
    from settings import VisionSettings
    from taught_poses import TaughtPoses
    settings = settings or VisionSettings.from_env()
    pose = str(z["pose"]) if "pose" in z else "scan_workbox"
    xyz, rpy = TaughtPoses(settings.pose_file).tcp(pose)
    return z["color"], z["depth"], list(xyz), list(rpy)


def main() -> None:
    from settings import VisionSettings
    if len(sys.argv) < 3 or sys.argv[1] not in ("make-ref", "check"):
        print(__doc__)
        sys.exit(1)
    settings = VisionSettings.from_env()
    if sys.argv[1] == "make-ref":
        path = Path(sys.argv[2])
        color, depth, xyz, rpy = load_npz(path, settings)
        he = HandEye.load(settings.handeye_path, width=color.shape[1])
        ref = make_ref(color, depth, CameraPose.from_handeye(he, xyz, rpy), path.name)
        REF_PATH.write_text(json.dumps(ref, ensure_ascii=False, indent=1))
        print(ref["note"])
        for L in ref["lines"]:
            print(f"  벽선 방향 {L['d']} 길이 {L['len']} mm, 지나는 점 {L['mu']}")
        print("저장", REF_PATH)
        return
    ref = load_ref()
    for p in sys.argv[2:]:
        color, depth, xyz, rpy = load_npz(Path(p), settings)
        he = HandEye.load(settings.handeye_path, width=color.shape[1])
        c = correct(color, depth, CameraPose.from_handeye(he, xyz, rpy), ref)
        print(Path(p).name, c.summary())


if __name__ == "__main__":
    main()
