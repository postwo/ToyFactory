"""hover 확인: 재료 위 hover 에 도착하면 사진을 찍어, 대상 재료가 화면에서 있어야 할 자리에 있는지 보고 어긋나면 팔을 옮겨 맞춘 뒤 잡는다.

2026-12-01 사용자 지시: hover 화면에서 재료 구멍의 크기와 그리퍼 몸체의 두 나사 사이 위치가 기준 화면
(Screenshot 12-17-22: 딸기 구멍이 두 나사 아래 가운데 쪽 화면 맨 아래에 보임)처럼 나와야 한다.
같은 날 자동 키팅에서 딸기 위 hover 가 목표보다 약 10 mm 어긋난 채 그냥 내려가, 손가락이 딸기를 밀어내고 빈 곳에서 닫혔다.

원리 (손목 카메라는 그리퍼에 붙어 있어서 두 나사와 손가락은 화면에서 늘 같은 자리):
  - 재료가 제대로 아래에 있을 때 화면 속 재료 덩어리는 가로 중심 u = 832, 윗변 v = 965 + 3.5 x (높이 - 22 mm) 에 온다.
    (오렌지 833·965, 키위 830·993, 딸기 ≈830·988 을 같은 날 손으로 맞춰 잡은 자리에서 쟀다.)
  - 대상 색(workbox_colors.json)에 가까운 덩어리를 화면 아래쪽에서 찾아 (u, 윗변 v) 를 잰다.
  - 잰 점과 있어야 할 점을 같은 높이의 평면에 손-눈 모델로 투영해 그 차이를 mm 로 구하고 그만큼 팔을 옮긴다.
    (모델의 절대 위치는 10 mm 쯤 틀리지만 가까운 두 점의 차이는 오렌지 실측 보정과 0.5 mm 안에서 맞았다.)
  - 대상이 안 보이거나 너무 많이 어긋나 있으면 내려가지 않고 멈춘다 (HOVER_NOT_FOUND / HOVER_OFF).
끄려면 환경 변수 FR5_HOVER_CHECK=0.
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))

U_TARGET = 832.0               # 있어야 할 가로 중심 [px, 1920x1080]
V_TOP_AT_22 = 965.0            # 높이 22 mm 재료의 있어야 할 윗변 v
V_TOP_PER_MM = 3.5             # 재료가 1 mm 높을 때 윗변이 내려가는 양 [px] (오렌지 22→965, 키위 30→993)
COLOR_TH = 22.0                # 색 거리 (face_check 와 같다)
MIN_V_PX = 620                 # 이 위(그리퍼 몸체·손가락)는 보지 않는다
WIDTH_PX = (150, 340)          # 대상 덩어리 가로 폭 (오렌지 252, 키위 256). 벽·골판지 같은 큰 덩어리를 거른다
TOP_MIN_PX = 850               # 윗변이 이보다 아래여야 한다 (대상은 화면 맨 아래 쪽에 보인다)
MIN_AREA_PX = 2500
TOL_MM = 2.5                   # 이 안이면 맞았다고 본다
MAX_MOVE_MM = 20.0             # 이보다 많이 옮겨야 하면 멈춘다
MAX_TRIES = 2


def enabled() -> bool:
    return os.environ.get("FR5_HOVER_CHECK", "1") != "0"


# 사용자가 hover 위치를 눈으로 "딱 맞다"고 확인한 자리에서 잰 화면 값 (가로 중심 u, 윗변 v). 재료마다 다르다:
# 둥근 재료는 윗변이 공의 윗부분이고 납작한 재료는 윗면 가장자리라서, 높이만으로 공식을 세우면 딸기에서 약 66 px(≈10 mm) 틀렸다.
#   orange   (833, 965)  2026-12-01 hover (573.5, 156.0) 사용자 맞춤 후 잡아 성공
#   kiwi     (830, 993)  hover (625.6, -16.7), 두 번 잡아 성공
#   strawberry (821, 934) hover (571.1, 45.0) 사용자 "딱 맞아" (z -63 으로 잡아 성공, 75 %)
# 여기 없는 재료는 아래 공식(오렌지·키위 2점)으로 추정한다 → 믿을 만하지 않으니 재료마다 사용자가 확인한 값을 넣어 간다.
REF_PX = {"orange": (833.0, 965.0), "kiwi": (830.0, 993.0), "strawberry": (821.0, 934.0)}


def target_px(height_mm: float, item: str | None = None) -> tuple[float, float]:
    if item in REF_PX:
        return REF_PX[item]
    return U_TARGET, V_TOP_AT_22 + V_TOP_PER_MM * (height_mm - 22.0)


def find_target(color: np.ndarray, name: str, refs: dict, height_mm: float, item: str | None = None) -> dict | None:
    """hover 사진에서 대상 재료 덩어리의 (가로 중심 u, 윗변 v). 없으면 None."""
    import find_items as F
    lab = cv2.cvtColor(color, cv2.COLOR_BGR2LAB).astype(float)
    w = np.array([F.L_WEIGHT, 1.0, 1.0])
    dist = np.min(np.sqrt((((lab[..., None, :] - np.atleast_2d(refs[name])[None, None]) * w) ** 2).sum(-1)), -1)
    m = ((dist < COLOR_TH) & (F.cardboard_mask(color) == 0)).astype(np.uint8)
    m[:MIN_V_PX] = 0
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((9, 9), np.uint8))
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))
    n, _, st, ce = cv2.connectedComponentsWithStats(m)
    exp_u, exp_v = target_px(height_mm, item or name)
    best = None
    for i in range(1, n):
        area, width = int(st[i, cv2.CC_STAT_AREA]), int(st[i, cv2.CC_STAT_WIDTH])
        top = int(st[i, cv2.CC_STAT_TOP])
        if area < MIN_AREA_PX or not (WIDTH_PX[0] <= width <= WIDTH_PX[1]) or top < TOP_MIN_PX:
            continue
        c = {"u": float(ce[i][0]), "v_top": float(top), "area": area, "width": width}
        c["score"] = abs(c["u"] - exp_u) + abs(c["v_top"] - exp_v) * 0.5
        if best is None or c["score"] < best["score"]:
            best = c
    return best


def needed_move(he, tcp_xyz, tcp_rpy, meas_uv, height_mm: float, item: str | None = None) -> np.ndarray:
    """팔을 base x, y 로 얼마나 옮기면 잰 점이 있어야 할 점으로 오나 [mm]."""
    import box_correct as B
    cam = B.CameraPose.from_handeye(he, np.asarray(tcp_xyz, float), np.asarray(tcp_rpy, float))
    z = B.FLOOR_Z + height_mm
    tu, tv = target_px(height_mm, item)
    return cam.point_at_z(meas_uv[0], meas_uv[1], z)[:2] - cam.point_at_z(tu, tv, z)[:2]


def adjust(item: str, x: float, y: float, yaw: float, height_mm: float, logdir: Path | None = None) -> tuple[float, float]:
    """hover 에서 사진을 찍어 위치를 맞춘다. 맞춘 (x, y) 를 돌려준다. 대상을 못 찾거나 너무 어긋나면 P.Stop.
    손-눈은 바닥 보정을 하지 않은 것(HandEye.load)을 쓴다: 검증한 값(오렌지 실측과 0.5 mm 안)이 그렇게 구한 것이다."""
    import find_items as F
    import pick_item as P
    import runlog
    from handeye import HandEye
    from settings import VisionSettings
    refs = F.load_refs()
    he = HandEye.load(VisionSettings.from_env().handeye_path, width=1920)
    if logdir is None:
        logdir = F.results_dir() / time.strftime("hover_%Y%m%d_%H%M%S")
    logdir.mkdir(parents=True, exist_ok=True)
    for k in range(MAX_TRIES + 1):
        color, depth, xyz, rpy = P.capture(f"hover_check{k}", logdir, settle_s=1.0, frames=3)
        seen = find_target(color, item, refs, height_mm, item)
        tu, tv = target_px(height_mm, item)
        if seen is None:
            runlog.vision("hover", "not_found", cause_code="HOVER_NOT_FOUND", detail={"item": item, "xy": [round(x, 1), round(y, 1)],
                                                                                    "photo": str(logdir / f"hover_check{k}.npz")})
            raise P.Stop(f"{item}: hover 화면에서 대상 재료가 안 보입니다 (이 자리 아래에 없거나 밀렸습니다). 내려가지 않습니다.",
                         "HOVER_NOT_FOUND")
        mv = needed_move(he, xyz, rpy, (seen["u"], seen["v_top"]), height_mm, item)
        dist = float(np.linalg.norm(mv))
        print(f"  [hover 확인 {k}] 화면 u {seen['u']:.0f}, 윗변 v {seen['v_top']:.0f} (있어야 할 {tu:.0f}, {tv:.0f}) → 옮길 양 "
              f"({mv[0]:+.1f}, {mv[1]:+.1f}) mm = {dist:.1f} mm")
        runlog.vision("hover", "ok" if dist <= TOL_MM else "adjust", detail={
            "item": item, "u": round(seen["u"], 1), "v_top": round(seen["v_top"], 1), "move_mm": [round(float(mv[0]), 1), round(float(mv[1]), 1)],
            "photo": str(logdir / f"hover_check{k}.npz")})
        if dist <= TOL_MM:
            return x, y
        if dist > MAX_MOVE_MM:
            raise P.Stop(f"{item}: hover 화면에서 {dist:.0f} mm 어긋나 있습니다 (허용 {MAX_MOVE_MM:.0f} mm). 내려가지 않습니다.", "HOVER_OFF")
        if k == MAX_TRIES:
            print(f"  [hover 확인] {MAX_TRIES}번 맞춘 뒤에도 {dist:.1f} mm 남음 → 이 자리에서 잡습니다")
            return x, y
        x, y = x + float(mv[0]), y + float(mv[1])
        P.run_tool(["nudge_tool", "to", f"--ax={x:.1f}", f"--ay={y:.1f}", f"--az={xyz[2]:.1f}", f"--arx={P.VERTICAL_RX}",
                    "--ary=0", f"--arz={yaw:.2f}", "--min-z=0", f"--max-travel={MAX_MOVE_MM + 10:.0f}"], "hover 위치 맞춤", True, "approach")
    return x, y
