"""작업박스 재료 인식 (키팅용). 사진 한 장 → 재료 목록(종류·상태·로봇 좌표).

find_items.py(깊이로 찾고 색으로 종류를 정함)와 pick_item.py(위치 계산)를 가져다 쓰고, 그 파일들은 고치지 않는다.
이 파일이 더하는 것:
  1. 깊이 구멍 메우기. 오렌지처럼 깊이가 군데군데 비는 재료는 덩어리가 작아져서 find_items 의 최소 넓이
     (MIN_AREA_PX)에 걸려 버려졌다 (2026-11-30: 오렌지 덩어리 577 px², 기준 600 px²).
  2. 위치는 pick_item 과 같은 방법 (box_correct 로 카메라를 바닥에 맞추고, 구멍 픽셀의 시선이 "바닥 + 그 재료
     높이" 평면과 만나는 점) + 사람이 맞춘 보정 OFFSET_FIT (kitting/pick_offset_samples.json).
  3. 색이 애매한 덩어리는 재료가 하나씩이라는 점을 써서 1:1 로 짝지어 이름을 붙인다 (status unsure).

쓰는 곳: live_workbox.py (화면), publish_workbox.py (Unity 로 가는 토픽).
팔은 scan_workbox_r 에 있어야 위치가 맞다 (taught_poses 의 그 자세 TCP 로 계산한다).
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import List, Tuple

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import box_correct as B  # noqa: E402
import find_items as F  # noqa: E402
import pick_item as P  # noqa: E402

POSE = "scan_workbox_r"
FRAME = "fr5_base_mm"
UNKNOWN_HEIGHT_MM = 25.0     # 종류를 모르는 덩어리의 높이 (pick_item.scan_find 와 같다)

# 사람이 hover 에서 맞춘 보정 [mm] = (상수, x 계수, y 계수) · x, y 는 보정 전 위치(x_scan, y_scan).
# 2026-11-30 재료 7개 (pick_offset_samples.json): dx 잔차 최대 1.2 mm, dy 는 일차식이 안 맞아 상수.
# 박스 자리가 바뀌면 다시 구해야 한다.
OFFSET_FIT = {"dx": (19.37, -0.0301, 0.0129), "dy": (2.0, 0.0, 0.0), "model": "2026-11-30"}

# 깊이 구멍 메우기: 이 크기 창 안에 값이 이 비율 이상 있는 빈 픽셀만 주변 평균으로 채운다.
FILL_WINDOW_PX = 15
FILL_MIN_VALID = 0.35
# 최소 덩어리 넓이 [1/2 영상 px²]. find_items 는 600 인데 오렌지는 깊이가 40% 비어(그리퍼 그림자 아래) 553~609 px² 로 나온다.
# 오늘 스캔 16개: 520 이하에서 오렌지가 모두 잡히고, 450 까지 다른 덩어리는 늘지 않았다. 400 에서 한 스캔에 11번째 덩어리가 생겼다.
MIN_AREA_PX = 500

NAMES_KO = {"grape": "포도", "strawberry": "딸기", "blueberry": "블루베리", "watermelon": "수박", "lemon": "레몬",
            "orange": "오렌지", "kiwi": "키위", "pineapple": "파인애플", "dragonfruit": "용과", "starfruit": "스타푸르트"}


def apply_offset(x: float, y: float) -> Tuple[float, float]:
    """보정 전 x, y → 보정을 더한 x, y."""
    dx = OFFSET_FIT["dx"][0] + OFFSET_FIT["dx"][1] * x + OFFSET_FIT["dx"][2] * y
    dy = OFFSET_FIT["dy"][0] + OFFSET_FIT["dy"][1] * x + OFFSET_FIT["dy"][2] * y
    return x + dx, y + dy


def fill_depth_holes(depth: np.ndarray, window: int = FILL_WINDOW_PX, min_valid: float = FILL_MIN_VALID) -> np.ndarray:
    """깊이가 0(없음)인 픽셀을, 주변에 값이 충분히 있으면(min_valid 비율 이상) 주변 평균으로 채운다. 원본은 바꾸지 않는다."""
    valid = (depth > 0).astype(np.float32)
    k = (window, window)
    total = cv2.boxFilter(depth.astype(np.float32) * valid, -1, k, normalize=False, borderType=cv2.BORDER_REFLECT)
    count = cv2.boxFilter(valid, -1, k, normalize=False, borderType=cv2.BORDER_REFLECT)
    fill = (depth == 0) & (count >= min_valid * window * window)
    out = depth.copy()
    out[fill] = (total[fill] / count[fill]).astype(depth.dtype)
    return out


def _r(v: float) -> float:
    return round(float(v), 1)


def assign_names(items: List[F.Item], refs) -> List[Tuple[str, str]]:
    """덩어리마다 (재료, 상태). 작업박스에는 같은 재료가 하나씩이라 색 거리 합이 가장 작게 1:1 로 짝짓는다
    (pick_item.scan_find 가 목표 하나에 하는 것과 같은 방법을 모든 덩어리에). 확실한(ok) 재료는 고정하고,
    애매한 덩어리는 남은 재료 중에서 배정하되 색 거리가 UNSURE_MAX_DIST 이하일 때만 이름을 붙인다 (status unsure)."""
    from scipy.optimize import linear_sum_assignment
    names = sorted(refs)
    ranks = [dict(P.color_rank(it.lab, refs)) for it in items]
    cost = np.array([[ranks[i].get(n, 1e3) for n in names] for i in range(len(items))], float).reshape(len(items), len(names))
    for i, it in enumerate(items):
        if it.status == "ok" and it.fruit in names:
            cost[i, :] = 1e3
            cost[i, names.index(it.fruit)] = 0.0
    out = [(it.fruit, it.status) for it in items]
    if len(items):
        for i, j in zip(*linear_sum_assignment(cost)):
            if items[i].status == "ok":
                continue
            if cost[i, j] <= P.UNSURE_MAX_DIST:
                out[i] = (names[j], "unsure")
    return out


def item_entries(items: List[F.Item], cam: B.CameraPose, refs) -> List[dict]:
    """찾은 덩어리 → 항목 (pick_item.scan_find 와 같은 위치 계산 + 보정). 각 재료는 자기 규격표 높이로 계산한다."""
    items = sorted(items, key=lambda t: t.id)
    out = []
    for it, (name, status) in zip(items, assign_names(items, refs)):
        h = P.FRUITS[name]["height"] if name in P.FRUITS else UNKNOWN_HEIGHT_MM
        if it.hole_visible and it.hole_px is not None:
            uv, z_aim = it.hole_px, B.FLOOR_Z + h
        else:                   # 구멍이 안 보이면 덩어리 중심을 공의 가운데 높이로 본다
            uv, z_aim = it.px, B.FLOOR_Z + h / 2
        xs, ys = cam.point_at_z(uv[0], uv[1], z_aim)[:2]
        x, y = apply_offset(float(xs), float(ys))
        out.append({"id": it.id, "fruit": name, "status": status, "x": _r(x), "y": _r(y), "z": _r(B.FLOOR_Z + h),
                    "height_mm": _r(h), "hole_visible": bool(it.hole_visible), "x_scan": _r(xs), "y_scan": _r(ys),
                    "px": [_r(it.px[0]), _r(it.px[1])], "color_dist": _r(it.color_dist)})
    return out


def analyze(color: np.ndarray, depth: np.ndarray, pose: str = POSE, fill_holes: bool = True, tcp=None) -> Tuple[List[dict], dict]:
    """(항목 목록, 보정 요약). tcp = (xyz, rpy) 를 주면 pose 이름 대신 그 자세로 계산한다 (팔이 저장된 자세에 없을 때). color 는 find_items.to_working_size 를 거친 1920x1080, depth 는 같은 크기 uint16."""
    from handeye import HandEye
    from settings import VisionSettings
    from taught_poses import TaughtPoses
    settings = VisionSettings.from_env()
    if fill_holes:
        depth = fill_depth_holes(depth)
    tcp_xyz, tcp_rpy = tcp if tcp is not None else TaughtPoses(settings.pose_file).tcp(pose)
    he0 = HandEye.load(settings.handeye_path, width=color.shape[1])
    corr = B.correct(color, depth, B.CameraPose.from_handeye(he0, tcp_xyz, tcp_rpy), B.load_ref(), use_walls=False)
    he = corr.cam.to_handeye(tcp_xyz, tcp_rpy)
    refs = F.load_refs()
    old_min = F.MIN_AREA_PX                  # find_items 파일은 고치지 않고, 이 호출 동안만 최소 넓이를 낮춘다
    F.MIN_AREA_PX = min(old_min, MIN_AREA_PX)
    try:
        items, _ = F.detect(color, depth, he, tcp_xyz, tcp_rpy, refs)
        items = F.merge_duplicates(items, float(he.k["fx"]), refs=refs)      # 같은 재료의 조각(가까이서 쪼개짐)을 하나로
    finally:
        F.MIN_AREA_PX = old_min
    return item_entries(items, corr.cam, refs), {"tilt_deg": round(corr.tilt_deg, 2), "dz_mm": round(corr.dz_mm, 1)}
