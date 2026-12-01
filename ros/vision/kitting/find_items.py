#!/usr/bin/env python3
"""작업박스(트레이) 안의 재료를 깊이로 찾고 색으로 종류를 정해, 로봇 좌표(작업 좌표계 0, mm)로 출력한다.

YOLO(fruit10_v2)는 예전 자리에서 학습해 새 작업박스 자리에서는 절반 넘게 놓친다(2026-11-25 확인).
그래서 이 도구는 모양·종류 학습 없이 찾는다.
  1. 바닥: 골판지 색 픽셀의 3D 점에 평면을 맞춘다 (카메라가 비스듬해도 된다).
  2. 재료: 바닥 평면보다 MIN_HEIGHT_MM 넘게 높고, 골판지 영역(볼록 껍질) 안에 있는 덩어리.
  3. 종류: 덩어리 윗면 색(구멍·그림자 제외)을 기준 색(Lab)과 비교해 가장 가까운 것.
  4. 구멍: 덩어리 안쪽에서 주변보다 어두운 둥근 점(블랙햇). 구멍이 보이면 구멍이 위를 향한 것이다.
  5. 좌표: 팀 handeye.json 과 찍을 때의 TCP 자세로 로봇 좌표로 바꾼다 (vision/handeye.py).

실행 (팔은 scan_workbox 자세, realsense2_camera 노드가 켜져 있어야 함):
  python3 kitting/find_items.py capture            # 컬러 + 깊이(15장 중앙값) 저장 → results/kitting/workbox_NN.npz
  python3 kitting/find_items.py find [파일.npz]    # 찾기. 결과 그림·JSON 을 같은 이름으로 저장 (파일 생략 시 가장 최근)
  python3 kitting/find_items.py live               # 카메라 영상에 찾은 결과를 계속 그림 (q 종료, s 저장)
"""
import argparse
import json
import sys
import time
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
VISION = HERE.parent
sys.path.insert(0, str(VISION))

from handeye import HandEye  # noqa: E402
from settings import VisionSettings  # noqa: E402
from taught_poses import TaughtPoses  # noqa: E402

POSE = "scan_workbox"
STEP = 2                    # 계산은 가로·세로 1/2 로 줄여서 한다 (1920x1080 → 960x540)
MIN_HEIGHT_MM = 10.0        # 바닥보다 이만큼 높아야 재료 (재료 높이 22~36 mm)
MAX_HEIGHT_MM = 70.0        # 이보다 높으면 손가락·벽 등 (재료가 아님)
MIN_AREA_PX = 600           # 1/2 영상 기준 최소 넓이 (재료 하나 ≈ 2000~3500 px)
MAX_AREA_PX = 8000
HULL_ERODE_PX = 12          # 재료 중심이 골판지 볼록 껍질을 이만큼 줄인 영역 안이어야 한다 (박스 벽 제외, 1/2 영상)
HULL_GROW_PX = 15           # 재료 모양은 껍질을 이만큼 넓힌 영역에서 잰다
HOLE_DARK_RATIO = 0.75      # 색을 잴 때: 덩어리 윗면 밝기 중앙값의 이 비율보다 어두운 곳(구멍·그림자)은 뺀다
# 구멍 찾기 (원본 해상도): 주변보다 국소적으로 어두운 둥근 점 = 블랙햇(닫기 - 원본).
# 덩어리 가장자리의 그림자·옆면은 안쪽으로 HOLE_EDGE_PX 줄인 영역 밖이라 빠진다.
HOLE_KERNEL_PX = 41         # 구멍 지름(약 20~30 px)보다 큰 원
HOLE_EDGE_PX = 14           # 덩어리 가장자리에서 이만큼 안쪽만 본다
HOLE_MIN_CONTRAST = 14      # 블랙햇 값(L 차이)이 이보다 커야 구멍 후보
HOLE_AREA_PX = (60, 2500)   # 구멍 후보 넓이 범위
# 붙어 있는 재료 나누기 (2026-11-26: 포도와 레몬이 맞닿아 한 덩어리 → 레몬으로 판단, 포도를 놓침).
# 덩어리 윤곽이 오목하면(넓이 / 볼록 껍질 넓이 < SPLIT_SOLIDITY) 거리 변환의 봉우리마다 원을 두고, 픽셀을 가장 깊이 들어간 원에 준다.
SPLIT_MIN_AREA_PX = 1800     # 1/2 영상 기준. 이보다 작은 덩어리는 나누지 않는다
SPLIT_SOLIDITY = 0.88
SPLIT_PEAK_GAP_PX = 21       # 봉우리 사이 최소 간격 (재료 지름 약 55 px 의 절반 이하)
SPLIT_PEAK_RATIO = 0.45      # 봉우리 높이가 덩어리 최대 거리값의 이 비율 이상
HOLE_MIN_ROUND = 0.45       # 둥근 정도 4πA/P² (원 = 1)
HOLE_COLOR_DIST = 22.0      # 덩어리 모양을 채울 때 재료 색으로 보는 거리 (Lab, 밝기 가중 L_WEIGHT)
L_WEIGHT = 0.3              # 밝기는 조명에 흔들려서 색(a, b)보다 덜 믿는다 (팀 fruit_colors.yaml 과 같음)
MIN_BOARD_AREA_PX = 40000   # 작업박스 골판지의 가장 큰 덩어리 최소 넓이 (1/2 영상 기준). scan_workbox_r 에서는 약 9.7만~10.2만(영상의 19~20 %),
                            # 팔이 다른 자리를 보면 5천대(1 %) → 그때는 재료를 찾지 않는다 (2026-12-01: 팔이 다른 자리에서 화면 오른쪽 끝의 케이블 등을 레몬·딸기로 인식)
MAX_COLOR_DIST = 9.0        # 이보다 멀면 종류를 모름(uncertain). 맞는 종류는 5 이하, 가장 가까운 다른 종류는 약 12 (2026-11-25 두 사진)
MIN_COLOR_MARGIN = 4.0      # 2등과의 거리 차가 이보다 작으면 모름
NODEPTH_COLOR_DIST = 22.0   # 깊이가 없는 곳에서 재료 색으로 볼 거리 (어느 기준 색이든)
                            # 2026-12-01: 15 → 22. 그리퍼 그림자 아래 오렌지가 기준 색과 14.7 떨어져 (색 기준 15 에 걸려) 후보에서 빠졌다.
NODEPTH_MIN_AREA_PX = 750   # 깊이 없는 후보의 최소 넓이 (1/2 영상). 색 기준을 넓히며 생긴 작은 가짜 후보(625~653)를 거른다. 오렌지는 850~1270
NODEPTH_HEIGHT_MM = 25.0    # 깊이가 없는 재료의 윗면 높이 추정값 (재료 높이 22~36 mm)

# 새 작업박스 자리(scan_workbox, 2026-11-25)에서 잰 윗면 색. OpenCV 8비트 Lab.
# 다시 잴 때: find 결과의 lab 값을 보고 고친다.
REFS: Dict[str, List[Tuple[float, float, float]]] = {}


@dataclass
class Item:
    id: int
    fruit: str                  # 영어 ID (FruitCatalog). 모르면 ''
    status: str                 # ok | uncertain
    color_dist: float
    second: str
    second_dist: float
    lab: Tuple[float, float, float]
    px: Tuple[float, float]     # 1920x1080 영상 위 중심
    area_px: int
    height_mm: float            # 바닥에서 윗면까지
    hole_visible: bool
    hole_px: Optional[Tuple[float, float]]
    base_xyz: Tuple[float, float, float]           # 윗면 중심 (로봇 좌표, mm)
    base_hole_xyz: Optional[Tuple[float, float, float]] = None
    cam_z_mm: float = 0.0                          # 윗면의 카메라 깊이(광축 방향 거리). 깊이 없이 찾으면 추정값
    notes: List[str] = field(default_factory=list)


FRUIT_DIAMETER_MM = 34.0    # 재료 지름(규격표 3.2~3.6 cm). 같은 재료의 조각인지 가르는 기준 길이
MERGE_FRAC = 0.6            # 지름의 이 비율 안에 있는 검출은 한 재료로 본다 (붙어 있는 두 재료는 중심이 지름 가까이 떨어져 있어 합쳐지지 않는다)
MERGE_FAR_FRAC = 1.3        # 옆으로 누운 긴 재료(레몬)는 조각 중심이 더 멀다: 지름의 이 비율 안이고 색이 거의 같으면(아래) 한 재료
MERGE_FAR_LAB = 6.0         # 같은 재료의 조각끼리 색 차이 2.3~3.8, 서로 다른 재료의 기준색 사이 최소 10.6 (밝기 가중 Lab)
_STATUS_RANK = {"ok": 0, "unsure": 1, "uncertain": 2}


def merge_duplicates(items: List[Item], fx: float, diameter_mm: float = FRUIT_DIAMETER_MM, frac: float = MERGE_FRAC, refs=None) -> List[Item]:
    """같은 재료가 여러 덩어리로 잡힌 것을 하나로 합친다. 재료가 가까울수록 크게 보여 깊이가 비는 반짝이는 윗면이 별도 덩어리가 되거나
    큰 덩어리가 쪼개진다 (2026-12-01 포도 hover: 블루베리 1개에 2개, 레몬 1개에 3개). 화면에서 지름이 몇 px 인지는 카메라 거리로 구한다.
    모양(위치·넓이)은 깊이로 찾은 가장 큰 덩어리를, 색 판정은 가장 좋은 쪽(확실한 정도, 색거리)을 쓴다."""
    seeds: List[List[Item]] = []
    for it in sorted(items, key=lambda t: (1 if t.notes else 0, -t.area_px)):      # 깊이로 찾은 큰 덩어리가 먼저 씨앗이 된다
        thr = frac * fx * diameter_mm / max(it.cam_z_mm, 100.0)
        for grp in seeds:
            s0 = grp[0]
            if np.hypot(it.px[0] - s0.px[0], it.px[1] - s0.px[1]) < max(thr, frac * fx * diameter_mm / max(s0.cam_z_mm, 100.0)):
                grp.append(it)
                break
        else:
            seeds.append([it])
    w = np.array([L_WEIGHT, 1.0, 1.0])

    def guess(t: Item) -> str:
        """색 순위 1등 재료 (확정이 아니어도). 가까이서 반짝이는 조각은 확정이 안 돼 '?' 지만 1등은 같은 재료인 경우가 많다."""
        if refs is None:
            return ""
        d = {n: float(np.min(np.sqrt((((np.atleast_2d(r) - np.asarray(t.lab, float)) * w) ** 2).sum(1)))) for n, r in refs.items()}
        return min(d, key=d.get)
    merged = True
    while merged and len(seeds) > 1:            # 둘째 조건: 더 멀어도 색이 거의 같거나 1등 추정 재료가 같으면 같은 재료 (재료는 하나씩)
        merged = False
        for i in range(len(seeds)):
            for j in range(i + 1, len(seeds)):
                a, b = seeds[i][0], seeds[j][0]
                far = MERGE_FAR_FRAC * fx * diameter_mm / max(min(a.cam_z_mm, b.cam_z_mm), 100.0)
                if (np.hypot(a.px[0] - b.px[0], a.px[1] - b.px[1]) < far
                        and (np.sqrt((((np.array(a.lab) - np.array(b.lab)) * w) ** 2).sum()) < MERGE_FAR_LAB
                             or (refs is not None and guess(a) == guess(b)))):
                    seeds[i] = seeds[i] + seeds[j]
                    del seeds[j]
                    merged = True
                    break
            if merged:
                break
    out = []
    for grp in seeds:
        best = min(grp, key=lambda t: (_STATUS_RANK.get(t.status, 3), t.color_dist))
        base = grp[0]
        if best is not base:
            base = replace(base, fruit=best.fruit, status=best.status, color_dist=best.color_dist, second=best.second,
                           second_dist=best.second_dist, lab=best.lab, notes=base.notes + [f"조각 {len(grp)}개를 하나로 합침"])
        elif len(grp) > 1:
            base = replace(base, notes=base.notes + [f"조각 {len(grp)}개를 하나로 합침"])
        out.append(base)
    return out


def load_refs() -> Dict[str, np.ndarray]:
    path = HERE / "workbox_colors.json"
    if path.exists():
        return {k: np.array(v, float) for k, v in json.loads(path.read_text())["refs"].items()}
    return {k: np.array(v, float) for k, v in REFS.items()}


def cardboard_mask(bgr: np.ndarray) -> np.ndarray:
    """골판지(갈색) 픽셀. 2026-11-25 scan_workbox 사진 기준 (HSV, OpenCV 범위)."""
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    m = ((h >= 8) & (h <= 22) & (s >= 50) & (s <= 170) & (v >= 90) & (v <= 220)).astype(np.uint8) * 255
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    return m


def camera_points(depth_mm: np.ndarray, k: dict, step: int) -> np.ndarray:
    """깊이 영상(줄인 크기) → 카메라 좌표 3D 점 [H, W, 3] mm. 깊이 0 은 nan."""
    h, w = depth_mm.shape
    u = (np.arange(w) * step + (step - 1) / 2.0)[None, :]
    v = (np.arange(h) * step + (step - 1) / 2.0)[:, None]
    z = depth_mm.astype(float)
    z[z == 0] = np.nan
    x = (u - k["cx"]) / k["fx"] * z
    y = (v - k["cy"]) / k["fy"] * z
    return np.dstack([x, y, z])


def fit_plane(pts: np.ndarray, iters: int = 300, tol: float = 3.0, seed: int = 0) -> Tuple[np.ndarray, float]:
    """RANSAC 평면 n·p + d = 0 (n 은 카메라 쪽을 향하게: d > 0 이 아니라 카메라 원점에서 n·p+d 가 양수... 아래 참고)."""
    rng = np.random.default_rng(seed)
    best, best_in = None, -1
    for _ in range(iters):
        a, b, c = pts[rng.choice(len(pts), 3, replace=False)]
        n = np.cross(b - a, c - a)
        norm = np.linalg.norm(n)
        if norm < 1e-6:
            continue
        n = n / norm
        d = -n @ a
        inl = np.abs(pts @ n + d) < tol
        cnt = int(inl.sum())
        if cnt > best_in:
            best, best_in = (n, d, inl), cnt
    n, d, inl = best
    # 안쪽 점으로 최소제곱 다시 맞추기
    p = pts[inl]
    centroid = p.mean(0)
    _, _, vt = np.linalg.svd(p - centroid, full_matrices=False)   # full 이면 N×N 행렬(수 GB)을 만든다
    n = vt[2]
    d = -n @ centroid
    if d < 0:            # 카메라 원점(0,0,0)에서 n·0 + d > 0 이 되게: 바닥 위(카메라 쪽)가 양수
        n, d = -n, -d
    return n, d


def find_hole(bgr: np.ndarray, blob_small: np.ndarray, color_lab: np.ndarray) -> Optional[Tuple[float, float]]:
    """덩어리(1/STEP 크기 마스크) 안에서 구멍 중심 (원본 픽셀). 없으면 None.

    깊이 덩어리는 벽 쪽 그림자 등으로 재료의 일부만 잡을 때가 있어서, 재료 색(color_lab)에 가까운 픽셀을 더해 모양을 채운다.
    """
    ys, xs = np.nonzero(blob_small)
    pad = HOLE_KERNEL_PX
    x0, x1 = max(0, xs.min() * STEP - pad), min(bgr.shape[1], (xs.max() + 1) * STEP + pad)
    y0, y1 = max(0, ys.min() * STEP - pad), min(bgr.shape[0], (ys.max() + 1) * STEP + pad)
    crop = bgr[y0:y1, x0:x1]
    mask = cv2.resize(blob_small.astype(np.uint8), (bgr.shape[1], bgr.shape[0]),
                      interpolation=cv2.INTER_NEAREST)[y0:y1, x0:x1]
    lab = cv2.cvtColor(crop, cv2.COLOR_BGR2LAB).astype(float)
    w = np.array([L_WEIGHT, 1.0, 1.0])
    near = (np.sqrt((((lab - color_lab) * w) ** 2).sum(-1)) < HOLE_COLOR_DIST).astype(np.uint8)
    near = cv2.morphologyEx(near, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    grown = cv2.dilate(mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (41, 41)))
    shape = (mask | (near & grown)).astype(np.uint8)            # 깊이 덩어리 + 그 근처의 같은 색
    num, labels, stats, _ = cv2.connectedComponentsWithStats(shape)
    if num > 1:
        overlap = [int((labels == j)[mask > 0].sum()) for j in range(1, num)]
        shape = (labels == 1 + int(np.argmax(overlap))).astype(np.uint8)
    cs, _ = cv2.findContours(shape * 255, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    filled = np.zeros_like(mask)
    cv2.drawContours(filled, cs, -1, 1, -1)                 # 구멍 자리(깊이·색 없음)도 덩어리에 넣는다
    inner = cv2.erode(filled, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (HOLE_EDGE_PX * 2 + 1,) * 2)) > 0
    light = cv2.GaussianBlur(cv2.cvtColor(crop, cv2.COLOR_BGR2LAB)[..., 0], (5, 5), 0)
    bh = cv2.morphologyEx(light, cv2.MORPH_BLACKHAT,
                          cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (HOLE_KERNEL_PX, HOLE_KERNEL_PX)))
    cand = ((bh > HOLE_MIN_CONTRAST) & inner).astype(np.uint8)
    cand = cv2.morphologyEx(cand, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    num, labels, stats, cents = cv2.connectedComponentsWithStats(cand)
    best, best_score = None, 0.0
    for j in range(1, num):
        a = stats[j, cv2.CC_STAT_AREA]
        if not HOLE_AREA_PX[0] <= a <= HOLE_AREA_PX[1]:
            continue
        cj, _ = cv2.findContours((labels == j).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        per = cv2.arcLength(cj[0], True)
        roundness = 4 * np.pi * a / (per * per) if per > 0 else 0
        if roundness < HOLE_MIN_ROUND:
            continue
        score = float(bh[labels == j].sum()) * roundness
        if score > best_score:
            best, best_score = cents[j], score
    if best is None:
        return None
    return float(best[0] + x0), float(best[1] + y0)


def classify(color: np.ndarray, refs: Dict[str, np.ndarray]) -> Tuple[str, str, float, str, float]:
    """색 → (종류, ok|uncertain, 1등 거리, 2등 종류, 2등 거리). 모르면 종류는 ''."""
    if not refs:
        return '', 'uncertain', float('inf'), '', float('inf')
    w = np.array([L_WEIGHT, 1.0, 1.0])
    dists = {name: float(np.min(np.sqrt((((np.atleast_2d(ref) - color) * w) ** 2).sum(1)))) for name, ref in refs.items()}
    order = sorted(dists, key=dists.get)
    fruit, d1 = order[0], dists[order[0]]
    second, d2 = (order[1], dists[order[1]]) if len(order) > 1 else ('', float('inf'))
    ok = d1 <= MAX_COLOR_DIST and d2 - d1 >= MIN_COLOR_MARGIN
    return (fruit if ok else ''), ('ok' if ok else 'uncertain'), d1, second, d2


def ray_to_height(u: float, v: float, k: dict, n: np.ndarray, d: float, h_mm: float) -> np.ndarray:
    """픽셀 (u, v) 방향의 광선이 바닥 평면(n·p + d = 0)에서 h_mm 위 평면과 만나는 카메라 좌표 점."""
    ray = np.array([(u - k["cx"]) / k["fx"], (v - k["cy"]) / k["fy"], 1.0])
    t = (h_mm - d) / (n @ ray)          # n·(t·ray) + d = h
    return t * ray


def split_touching(obj: np.ndarray):
    """connectedComponentsWithStats 와 같은 반환값. 오목한(붙은 재료) 덩어리는 봉우리 원 기준으로 나눈다."""
    num, labels, stats, _ = cv2.connectedComponentsWithStats(obj)
    out = np.zeros(labels.shape, np.int32)
    nid = 0
    for i in range(1, num):
        m = (labels == i).astype(np.uint8)
        area = int(stats[i, cv2.CC_STAT_AREA])
        parts = [m]
        if area >= SPLIT_MIN_AREA_PX:
            cnts, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            hull_area = cv2.contourArea(cv2.convexHull(max(cnts, key=cv2.contourArea)))
            if hull_area > 0 and area / hull_area < SPLIT_SOLIDITY:
                dt = cv2.distanceTransform(m, cv2.DIST_L2, 5)
                k = np.ones((SPLIT_PEAK_GAP_PX, SPLIT_PEAK_GAP_PX), np.uint8)
                peaks = ((dt >= cv2.dilate(dt, k)) & (dt >= SPLIT_PEAK_RATIO * dt.max())).astype(np.uint8)
                ys, xs = np.nonzero(peaks)
                seeds = []                                  # 봉우리마다 (x, y, 반지름) 하나씩 (붙은 봉우리 픽셀은 하나로)
                for x, y in sorted(zip(xs, ys), key=lambda p: -dt[p[1], p[0]]):
                    if all(np.hypot(x - sx, y - sy) >= SPLIT_PEAK_GAP_PX for sx, sy, _ in seeds):
                        seeds.append((x, y, float(dt[y, x])))
                if len(seeds) >= 2:
                    # 각 픽셀을 "봉우리 원 안쪽으로 가장 깊은" 재료에 준다: 점수 = 반지름 - 중심까지 거리 (크기가 다른 원도 맞게 나뉜다)
                    my, mx = np.nonzero(m)
                    score = np.stack([r - np.hypot(mx - sx, my - sy) for sx, sy, r in seeds])
                    owner = np.argmax(score, axis=0)
                    parts = []
                    for j in range(len(seeds)):
                        q = np.zeros_like(m)
                        q[my[owner == j], mx[owner == j]] = 1
                        parts.append(q)
        for q in parts:
            nid += 1
            out[q > 0] = nid
    stats_out = np.zeros((nid + 1, 5), np.int32)
    cents_out = np.zeros((nid + 1, 2), float)
    for j in range(1, nid + 1):
        ys, xs = np.nonzero(out == j)
        stats_out[j] = [xs.min(), ys.min(), xs.max() - xs.min() + 1, ys.max() - ys.min() + 1, len(xs)]
        cents_out[j] = [xs.mean(), ys.mean()]
    return nid + 1, out, stats_out, cents_out


def detect(bgr: np.ndarray, depth: np.ndarray, hand_eye: HandEye, tcp_xyz, tcp_rpy,
           refs: Dict[str, np.ndarray]) -> Tuple[List[Item], dict]:
    k = hand_eye.k
    small = cv2.resize(bgr, (bgr.shape[1] // STEP, bgr.shape[0] // STEP), interpolation=cv2.INTER_AREA)
    dsmall = depth[STEP // 2::STEP, STEP // 2::STEP][:small.shape[0], :small.shape[1]]
    pts = camera_points(dsmall, k, STEP)
    valid = np.isfinite(pts[..., 2])

    board = cardboard_mask(small) > 0
    board_pts = pts[board & valid]
    if len(board_pts) < 500:
        raise RuntimeError("골판지(작업박스 바닥)가 거의 안 보입니다. scan_workbox 자세인지 확인하세요.")
    n, d = fit_plane(board_pts[:: max(1, len(board_pts) // 20000)])
    height = np.where(valid, pts @ n + d, np.nan)          # 바닥 위 높이 mm

    # 작업박스 영역 = 골판지의 가장 큰 덩어리의 볼록 껍질을 조금 줄인 것
    cnts, _ = cv2.findContours(board.astype(np.uint8) * 255, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    big = max(cnts, key=cv2.contourArea)
    if cv2.contourArea(big) < MIN_BOARD_AREA_PX:
        raise RuntimeError(f"작업박스(골판지)가 화면에 충분히 안 보입니다 (넓이 {cv2.contourArea(big):.0f} < {MIN_BOARD_AREA_PX} px). "
                           "팔이 scan_workbox 자세인지 확인하세요.")
    tray = np.zeros(board.shape, np.uint8)
    cv2.fillConvexPoly(tray, cv2.convexHull(big), 255)
    # 덩어리 모양은 껍질을 조금 넓힌 영역에서 잰다 (골판지 껍질이 가장자리 재료를 반쯤 자르는 일이 있다)
    hull = cv2.dilate(tray, np.ones((HULL_GROW_PX * 2 + 1,) * 2, np.uint8))
    tray = cv2.erode(tray, np.ones((HULL_ERODE_PX * 2 + 1,) * 2, np.uint8))   # 재료로 칠지는 중심이 이 안인지로

    obj = ((height > MIN_HEIGHT_MM) & (height < MAX_HEIGHT_MM) & (hull > 0)).astype(np.uint8) * 255
    obj = cv2.morphologyEx(obj, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    obj = cv2.morphologyEx(obj, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
    num, labels, stats, cents = split_touching(obj)

    lab_img = cv2.cvtColor(small, cv2.COLOR_BGR2LAB).astype(float)
    items: List[Item] = []
    for i in range(1, num):
        area = int(stats[i, cv2.CC_STAT_AREA])
        if area < MIN_AREA_PX or area > MAX_AREA_PX:
            continue
        if tray[int(round(cents[i][1])), int(round(cents[i][0]))] == 0:   # 중심이 작업박스 가장자리 밖
            continue
        blob = labels == i
        hts = height[blob]
        top_h = float(np.nanpercentile(hts, 90))
        top = blob & (height > top_h * 0.6)                 # 윗면 근처만 (옆면·그림자 제외)
        labs = lab_img[top]
        light = labs[:, 0]
        dark = light < np.median(light) * HOLE_DARK_RATIO
        color = np.median(labs[~dark], axis=0) if (~dark).sum() > 20 else np.median(labs, axis=0)

        ys, xs = np.nonzero(top)
        cx, cy = xs.mean(), ys.mean()
        p_top = np.nanmedian(pts[top], axis=0)
        u, v = cx * STEP + STEP / 2, cy * STEP + STEP / 2
        base = hand_eye.to_base(u, v, float(p_top[2]), tcp_xyz, tcp_rpy)

        hole_px = find_hole(bgr, blob, color)
        hole_visible = hole_px is not None
        base_hole = None
        if hole_visible:
            base_hole = tuple(float(x) for x in hand_eye.to_base(hole_px[0], hole_px[1], float(p_top[2]),
                                                                 tcp_xyz, tcp_rpy))

        fruit, status, d1, second, d2 = classify(color, refs)
        items.append(Item(id=len(items), fruit=fruit, status=status, color_dist=round(d1, 1), second=second,
                          second_dist=round(d2, 1), lab=tuple(round(float(x), 1) for x in color),
                          px=(round(float(u), 1), round(float(v), 1)), area_px=area, height_mm=round(top_h, 1),
                          hole_visible=hole_visible, hole_px=hole_px,
                          base_xyz=tuple(round(float(x), 1) for x in base),
                          base_hole_xyz=None if base_hole is None else tuple(round(x, 1) for x in base_hole),
                          cam_z_mm=round(float(p_top[2]), 1)))
    # 깊이가 없는 곳(손가락이 적외선 카메라 한쪽을 가리는 그림자): 재료 색에 가까운 덩어리를 색으로만 찾는다.
    # 3D 는 그 방향의 광선이 바닥 + NODEPTH_HEIGHT_MM 평면과 만나는 점으로 추정한다.
    if refs:
        all_refs = np.vstack([np.atleast_2d(r) for r in refs.values()])
        w = np.array([L_WEIGHT, 1.0, 1.0])
        dmin = np.min(np.sqrt((((lab_img[..., None, :] - all_refs[None, None]) * w) ** 2).sum(-1)), axis=-1)
        cand = (~valid) & (~board) & (hull > 0) & (dmin < NODEPTH_COLOR_DIST) & (obj == 0)
        cand = cv2.morphologyEx(cand.astype(np.uint8), cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
        cand = cv2.morphologyEx(cand, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
        num2, labels2, stats2, cents2 = cv2.connectedComponentsWithStats(cand)
        for i in range(1, num2):
            area = int(stats2[i, cv2.CC_STAT_AREA])
            if area < max(MIN_AREA_PX, NODEPTH_MIN_AREA_PX) or area > MAX_AREA_PX:
                continue
            if tray[int(round(cents2[i][1])), int(round(cents2[i][0]))] == 0:
                continue
            blob = labels2 == i
            labs = lab_img[blob]
            light = labs[:, 0]
            dark = light < np.median(light) * HOLE_DARK_RATIO
            color = np.median(labs[~dark], axis=0) if (~dark).sum() > 20 else np.median(labs, axis=0)
            fruit, status, d1, second, d2 = classify(color, refs)
            u, v = cents2[i][0] * STEP + STEP / 2, cents2[i][1] * STEP + STEP / 2
            p_cam = ray_to_height(u, v, k, n, d, NODEPTH_HEIGHT_MM)
            base = hand_eye.to_base(u, v, float(p_cam[2]), tcp_xyz, tcp_rpy)
            hole_px = find_hole(bgr, blob, color)
            base_hole = None
            if hole_px is not None:
                ph = ray_to_height(hole_px[0], hole_px[1], k, n, d, NODEPTH_HEIGHT_MM)
                base_hole = tuple(round(float(x), 1) for x in hand_eye.to_base(hole_px[0], hole_px[1], float(ph[2]),
                                                                              tcp_xyz, tcp_rpy))
            items.append(Item(id=len(items), fruit=fruit, status=status, color_dist=round(d1, 1), second=second,
                              second_dist=round(d2, 1), lab=tuple(round(float(x), 1) for x in color),
                              px=(round(float(u), 1), round(float(v), 1)), area_px=area,
                              height_mm=NODEPTH_HEIGHT_MM, hole_visible=hole_px is not None, hole_px=hole_px,
                              base_xyz=tuple(round(float(x), 1) for x in base), base_hole_xyz=base_hole,
                              cam_z_mm=round(float(p_cam[2]), 1), notes=["깊이 없음: 색으로 찾고 높이는 추정"]))

    debug = {"plane_n": n.round(4).tolist(), "plane_d": round(float(d), 1), "board_px": int(board.sum()),
             "tray_mask": tray, "obj_mask": obj}
    return items, debug


def draw(bgr: np.ndarray, items: List[Item], debug: Optional[dict] = None) -> np.ndarray:
    out = bgr.copy()
    if debug is not None:
        tray = cv2.resize(debug["tray_mask"], (bgr.shape[1], bgr.shape[0]), interpolation=cv2.INTER_NEAREST)
        cs, _ = cv2.findContours(tray, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        cv2.drawContours(out, cs, -1, (255, 255, 0), 2)
    for it in items:
        col = (0, 200, 0) if it.status == 'ok' else (0, 0, 255)
        if it.status == 'ok' and it.notes:
            col = (0, 200, 255)          # 깊이 없이 색으로만 찾음
        x, y = int(it.px[0]), int(it.px[1])
        cv2.circle(out, (x, y), 45, col, 3)
        if it.hole_px:
            cv2.circle(out, (int(it.hole_px[0]), int(it.hole_px[1])), 6, (255, 0, 255), -1)
        label = f"#{it.id} {it.fruit or '?'} d{it.color_dist:.0f} h{it.height_mm:.0f}"
        cv2.putText(out, label, (x - 60, y - 55), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 0), 5)
        cv2.putText(out, label, (x - 60, y - 55), cv2.FONT_HERSHEY_SIMPLEX, 0.8, col, 2)
        xyz = f"({it.base_xyz[0]:.0f},{it.base_xyz[1]:.0f},{it.base_xyz[2]:.0f})"
        cv2.putText(out, xyz, (x - 60, y + 70), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 0), 5)
        cv2.putText(out, xyz, (x - 60, y + 70), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
    return out


def results_dir() -> Path:
    d = VisionSettings.from_env().results_dir / "kitting"
    d.mkdir(parents=True, exist_ok=True)
    return d


# 마지막 grab 에서 카메라가 보낸 원래 크기 (폭, 높이). 키워서 넘겼는지 기록에 남기는 데 쓴다.
LAST_SOURCE_WH: Tuple[int, int] = (0, 0)


def to_working_size(color: np.ndarray, depth: np.ndarray, size: Tuple[int, int]):
    """키팅 인식은 1920x1080 기준 픽셀 값(넓이·커널·화면 위치)으로 맞춰 놓았다. 카메라가 같은 화면비의 더 작은
    영상(예: 1280x720, 2026-11-28 팀 설정. 1920 영상의 YOLO 화면이 버벅여 낮춤)을 보내면 그 크기로 키운다.
    D435 컬러 1280 과 1920 은 같은 화각이다 (handeye.json 내부값 fx·fy·cx·cy 가 정확히 2/3) → 키운 영상에 1920 내부값을 쓴다.
    컬러는 보간, 깊이는 가장 가까운 값 (깊이를 섞으면 물체 가장자리에 없는 높이가 생긴다). 세부가 늘지는 않는다."""
    w, h = size
    ch, cw = color.shape[:2]
    if (cw, ch) == (w, h):
        return color, depth
    if abs(cw * h - ch * w) > max(w, h) or cw > w:
        raise SystemExit(f"카메라 영상 {cw}x{ch} 를 {w}x{h} 로 맞출 수 없습니다 (화면비가 다르거나 더 큼). "
                         "realsense 실행 값(rgb_camera.color_profile)을 확인하세요.")
    if depth.shape[:2] != (ch, cw):
        raise SystemExit(f"깊이 {depth.shape[1]}x{depth.shape[0]} 가 컬러 {cw}x{ch} 와 다릅니다. "
                         "align_depth.enable:=true 로 컬러에 정렬된 깊이를 쓰세요.")
    return (cv2.resize(color, (w, h), interpolation=cv2.INTER_LINEAR),
            cv2.resize(depth, (w, h), interpolation=cv2.INTER_NEAREST))


def grab(count: int = 15):
    global LAST_SOURCE_WH
    import rclpy
    from camera_stream import CameraStream
    settings = VisionSettings.from_env()
    rclpy.init()
    s = CameraStream(settings)
    try:
        deadline = time.time() + 10
        while not s.has_frames():
            if time.time() > deadline:
                raise SystemExit("카메라 영상이 안 옵니다. realsense2_camera 노드와 ROS_DOMAIN_ID 를 확인하세요.")
            s.spin_once(0.1)
        ds = np.stack(s.collect_depth(count)).astype(float)
        ds[ds == 0] = np.nan
        with np.errstate(all="ignore"):
            depth = np.nan_to_num(np.nanmedian(ds, 0)).astype(np.uint16)
        color = s.color.copy()
        LAST_SOURCE_WH = (color.shape[1], color.shape[0])
        return to_working_size(color, depth, (settings.color_width, settings.color_height))
    finally:
        s.destroy_node()
        rclpy.shutdown()


def run_find(color, depth, pose: str, out_stem: Path) -> List[Item]:
    settings = VisionSettings.from_env()
    tcp_xyz, tcp_rpy = TaughtPoses(settings.pose_file).tcp(pose)
    he = HandEye.load(settings.handeye_path, width=color.shape[1])
    items, debug = detect(color, depth, he, tcp_xyz, tcp_rpy, load_refs())
    print(f"바닥 평면 n {debug['plane_n']} d {debug['plane_d']} (골판지 {debug['board_px']} px), 찾은 재료 {len(items)}개")
    for it in sorted(items, key=lambda t: (t.px[1], t.px[0])):
        hole = "구멍 위" if it.hole_visible else "구멍 안 보임"
        print(f"#{it.id:2d} {it.fruit or '?':12s} {it.status:9s} 색거리 {it.color_dist:5.1f} (2등 {it.second} {it.second_dist:5.1f}) "
              f"Lab {it.lab}  높이 {it.height_mm:4.1f}  {hole:7s}  xyz {it.base_xyz}")
    cv2.imwrite(str(out_stem.with_suffix(".jpg")), draw(color, items, debug))
    out_stem.with_suffix(".json").write_text(json.dumps([asdict(i) for i in items], ensure_ascii=False, indent=1))
    print("저장", out_stem.with_suffix(".jpg"), out_stem.with_suffix(".json"))
    return items


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["capture", "find", "live"])
    ap.add_argument("file", nargs="?", type=Path)
    ap.add_argument("--pose", default=POSE, help="찍은 자세 이름 (taught_poses.csv)")
    a = ap.parse_args()
    out = results_dir()

    if a.cmd == "capture":
        color, depth = grab()
        n = len(list(out.glob("workbox_*.npz"))) + 1
        path = a.file or out / f"workbox_{n:02d}.npz"
        np.savez_compressed(path, color=color, depth=depth, pose=a.pose)
        print("저장", path)
    elif a.cmd == "find":
        path = a.file or max(out.glob("workbox_*.npz"), key=lambda p: p.stat().st_mtime)
        z = np.load(path)
        run_find(z["color"], z["depth"], str(z["pose"]) if "pose" in z else a.pose, path.with_name(path.stem + "_found"))
    else:
        run_live(a.pose, out)


def run_live(pose: str, out: Path) -> None:
    """카메라 영상에 찾은 결과를 계속 그린다. 깊이는 최근 5장의 중앙값. q 종료, s 저장(그림 + npz)."""
    import rclpy
    from camera_stream import CameraStream
    settings = VisionSettings.from_env()
    tcp_xyz, tcp_rpy = TaughtPoses(settings.pose_file).tcp(pose)
    refs = load_refs()
    win = "kitting find_items (q 종료, s 저장)"
    cv2.namedWindow(win, cv2.WINDOW_NORMAL)
    cv2.resizeWindow(win, 1920, 1080)
    rclpy.init()
    s = CameraStream(settings, buffer_size=5)
    he = None
    try:
        last_print = 0.0
        while True:
            s.spin_once(0.01)
            if not s.has_frames() or len(s._depth_buffer) < 3:
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break
                continue
            color = s.color.copy()
            ds = np.stack(list(s._depth_buffer)).astype(float)
            ds[ds == 0] = np.nan
            with np.errstate(all="ignore"):
                depth = np.nan_to_num(np.nanmedian(ds, 0)).astype(np.uint16)
            if he is None:
                he = HandEye.load(settings.handeye_path, width=color.shape[1])
            try:
                items, debug = detect(color, depth, he, tcp_xyz, tcp_rpy, refs)
                shown = draw(color, items, debug)
                summary = " | ".join(f"{i.fruit or '?'}({i.status})" for i in sorted(items, key=lambda t: t.px)) \
                    or "(재료 없음)"
                msg = f"{len(items)}개: {summary}"
            except RuntimeError as e:
                items, shown, msg = [], color.copy(), str(e)
            cv2.putText(shown, f"{len(items)} items", (20, 50), cv2.FONT_HERSHEY_SIMPLEX, 1.5, (0, 0, 0), 6)
            cv2.putText(shown, f"{len(items)} items", (20, 50), cv2.FONT_HERSHEY_SIMPLEX, 1.5, (0, 255, 255), 3)
            cv2.imshow(win, shown)
            if time.time() - last_print > 1.0:
                last_print = time.time()
                print(msg, flush=True)
            key = cv2.waitKey(1) & 0xFF
            if key == ord("q"):
                break
            if key == ord("s"):
                stem = out / time.strftime("live_%Y%m%d_%H%M%S")
                cv2.imwrite(str(stem.with_suffix(".jpg")), shown)
                np.savez_compressed(stem.with_suffix(".npz"), color=color, depth=depth, pose=pose)
                print("저장", stem.with_suffix(".jpg"), flush=True)
    finally:
        cv2.destroyAllWindows()
        s.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()
