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
# 재료별 폭 상한 (2026-12-02): 블루베리는 hover 에서 화면 아래로 반쯤 잘려 폭이 366~399 px 로 나와 기본 상한(340)에 걸려 "안 보임"으로 멈췄다.
WIDTH_MAX_ITEM = {"blueberry": 420}
# 12-02: 블루베리는 색 거리 마스크가 노출에 따라 골판지와 붙어(화면 전체 덩어리) 안 보였고, 근처 찾기는 레몬을 블루베리로 잡았다.
# 진한 파랑(OpenCV 색상 95~125, 채도 ≥160)만 보면 hover 사진 5장 모두 가로 833~842 px (있어야 할 832) 에서 분리된다. 연보라 포도(채도 122)는 안 걸린다.
# 값은 (색상 하한, 색상 상한, 채도 하한, 명도 하한[, 채도 상한]).
# 2026-12-03 포도: 색 거리 마스크가 그늘진 골판지와 붙어 폭 696 px 덩어리가 되어 걸러지고, 별과일 옆 작은 덩어리를 포도로 잡아
# 93 mm 어긋났다며 멈췄다. 저장된 hover 사진(12-02·12-03 포도 6번)에서 포도는 색상 111~114, 채도 70~90, 블루베리는 색상 100~104,
# 채도 150 이상, 골판지는 색상 18 이다. 색상 106~130, 채도 40~140 이면 포도만 남는다.
HSV_ITEMS = {"blueberry": (95, 125, 160, 60), "grape": (106, 130, 40, 60, 140)}
# 12-02: 키위는 구멍 속(어두운 올리브색)이 색 마스크에서 빠져 덩어리가 좌우로 갈라져 폭 필터에 걸렸다. 닫힘 커널을 키워 한 덩어리로 합친다.
CLOSE_ITEM = {"kiwi": 71, "lemon": 71}
# 있어야 할 자리에서 이보다 먼 덩어리는 대상으로 보지 않는다 (처음 확인·근처 찾기 모두). 12-03 사용자: 스캔 위치는 잘 맞고,
# 가까이 가서 못 찾는 것이 문제 → 먼 덩어리를 잡고 멈추지 말고 근처에서 다시 찾는다. 12-02 실제 hover 첫 확인 23번의 어긋남은
# 가로 -69~+84 px, 윗변 -5~+118 px (최대 16.7 mm). 그보다 넉넉히 둔다.
NEAR_MAX_DU, NEAR_MAX_DV = 250.0, 150.0
TOP_MIN_PX = 760               # 윗변이 이보다 아래여야 한다 (대상은 화면 맨 아래 쪽에 보인다)
                               # 2026-12-03: 850 → 760. 스타푸르트가 기준(v 881)보다 40 px 위(841)에 보여 버려졌다 (HOVER_NOT_FOUND).
                               # 엉뚱한 덩어리는 있어야 할 자리 근처만 보는 조건(NEAR_MAX_DU/DV)이 거른다.
MIN_AREA_PX = 2500
TOL_MM = 2.5                   # 이 안이면 맞았다고 본다
MAX_MOVE_MM = 20.0             # 이보다 많이 옮겨야 하면 멈춘다
MAX_TRIES = 3                  # 위치 맞춤으로 옮기는 최대 횟수 (12-03 사용자: 최대 3번)
# 못 찾았을 때 (2026-12-02 사용자 지시): 처음부터 다시 하지 않고 hover 자리 근처에서 조금씩 옮기며 다시 찍어 찾는다. (dx, dy) [mm], 처음 자리 기준.
# (0, 0) 은 옮기지 않고 다시 찍기만 한다 (노출이 바뀌어 한 번 놓칠 수 있다).
# 12-02 수정: 그리퍼 방향(rz)이 바뀌면 "화면 위쪽"이 가리키는 로봇 방향이 바뀐다 (rz -172.8 에서는 -y, 6.7 에서는 +y, -109.3 에서는 +x).
# 그래서 로봇 x/y 고정이 아니라 현재 자세의 손-눈 모델로 구한 "앞쪽(= 팔이 그쪽으로 가면 재료가 화면 위로 올라옴)·오른쪽" 기준으로 옮긴다.
# (앞쪽 mm, 오른쪽 mm). 재료가 화면 맨 아래에 걸려 안 보이는 경우가 많아 앞쪽을 먼저 늘린다.
# 12-03 사용자: 재인식은 최대 3번. 12-02 첫 확인에서 재료는 늘 기준보다 화면 아래(윗변 +0~118 px)에 있었고, 못 찾은 사진(오렌지)도
# 화면 맨 아래에 잘려 있었다 → 3번 모두 앞쪽 10 mm(재료가 화면 위로 올라옴)에, 가로는 가운데·오른쪽·왼쪽.
SEARCH_STEPS = [(10, 0), (10, 8), (10, -8)]


def enabled() -> bool:
    return os.environ.get("FR5_HOVER_CHECK", "1") != "0"


# [공통 기준 모습 — 2026-12-02 사용자] hover 완료 화면에서 재료 구멍이 화면 맨 아래에 "잘리기 직전" 거의 맞닿아 있고(구멍 전체가 보임),
# 그리퍼 몸체 두 나사에서 내린 선(왼쪽 x≈795 수직, 오른쪽은 (1115,370)→(905,1040)) 사이에 들어온다. 납작한 재료는 손가락이 무늬 면을 잡는
# 방향(orient_check + face_check 로 정한 rz)에서만 이 기준이 의미가 있다. 아래 값은 모두 그 모습에서 잰 덩어리 (u, v_top).
# 사용자가 hover 위치를 눈으로 "딱 맞다"고 확인한 자리에서 잰 화면 값 (가로 중심 u, 윗변 v). 재료마다 다르다:
# 둥근 재료는 윗변이 공의 윗부분이고 납작한 재료는 윗면 가장자리라서, 높이만으로 공식을 세우면 딸기에서 약 66 px(≈10 mm) 틀렸다.
#   orange   (834, 962)  2026-12-02 hover (704.8, -23.4) rz -12.7(손가락이 무늬 면을 잡는 방향: orient_check+face_check 로 정함),
#                        hover 완료 화면에서 잼 → 잡아 성공(59 %). 사진 results/kitting/hover_ref_orange_20261202_022724/
#                        (12-01 값 (833, 965) 과 3 px 이내로 같다)
#   kiwi     (881, 971)  2026-12-02 hover (712.8, 160.5) rz -33.7(같은 방법), 사용자 "딱 좋아" → 잡아 성공(58 %).
#                        사진 results/kitting/hover_ref_kiwi_20261202_023506/ (구멍이 화면 맨 아래에 반쯤 걸림)
#                        (12-01 값 (830, 993) 은 대체. 방향 확인 없이 맞춘 값이었다)
#   strawberry (821, 934) hover (571.1, 45.0) 사용자 "딱 맞아" (z -63 으로 잡아 성공, 75 %)
#   blueberry (851, 948) 2026-12-02 hover (633.5, -14.1) 사용자 "딱 좋다" 로 잡아 성공(76 %), 그 자리에서 다시 찍어 잼.
#                         구멍 중심 (849, 1029), 사진 results/kitting/hover_ref_blueberry_20261202_011524/
#   grape     (832, 936)  2026-12-02 사용자 제공 화면 (Downloads/image (2).png, 위 블루베리는 image (1).png).
#                        12-03: 포도를 색상(HSV_ITEMS)으로 찾게 바꾸며 v 936 → 942. 같은 사진 12장에서 새 마스크의 윗변이 +5~7 px
#                        (평균 +6) 아래로 나와(윗면 반사가 빠짐) 같은 화면을 가리키도록 옮겼다. 사용자가 OK 한 12-03 hover 사진은 (834, 938).
#                         기준 모습: 구멍이 화면 맨 아래에 거의 닿고, 그리퍼 몸체의 두 나사에서 내린 선(왼쪽은 수직, 오른쪽은 비스듬)이
#                         구멍 양옆으로 모이는 자리 (구멍 중심 약 (846, 1025)). 다른 재료도 이 모습이 되게 맞춘다.
#                         (처음 저장한 (885, 916) 은 구멍이 위·오른쪽에 떠 있어 틀렸다. 12-02)
#   starfruit (860, 881)  2026-12-02 hover (627.4, 155.2) rz -24.8(orient_check 로 -7.8 → 앞 테두리 -17° 고쳐 -24.8, 앞면 민무늬),
#                         사용자가 구멍을 두 나사 선 사이로 옮겨 맞추고 "잡아봐" → 잡아 성공(59 %).
#                         사진 results/kitting/hover_ref_starfruit_20261202_032218/
#   pineapple (856, 925)  2026-12-02 hover (726.9, 40.4) rz -19.3(방향 확인: 자동 측정 실패 → 화면으로 앞 비탈면 무늬 확인 후 90° 돌림,
#                         -19.3 에서 앞면 민무늬·차이 -0.3°). 구멍이 두 나사 선 사이에 들어온 화면에서 "잡아봐" → 잡아 성공(58 %).
#                         사진 results/kitting/hover_ref_pineapple_20261202_032932/
#   dragonfruit (885, 894) 2026-12-02 hover (566.7, 128.9) rz -23.5(방향 확인: -113.5 에서 앞면 점무늬(pattern) → 90° 돌린 -23.5 에서 앞면 민무늬, 차이 +0.7°).
#                         구멍이 화면 맨 아래에 거의 닿는 화면에서 "잡아봐" → 잡아 성공(59 %). 가로는 구멍이 선 사이 오른쪽으로 약간 치우침.
#                         사진 results/kitting/hover_ref_dragonfruit_20261202_033951/
#   lemon     (824, 890)  2026-12-02 (처음 (820, 886) 은 색 거리 마스크로 잼 → 밝은 크림색 전용 마스크로 같은 승인 사진을 다시 잼) 사용자 제공 화면 (Pictures/Screenshots/2026-12-02_03-58.png → results/kitting/hover_ref_user_20261202/lemon_user.png)
#                         = hover (631.2, 74.6) rz 6.7 에서 "딱 좋아" 로 잡은 화면. 레몬은 구멍 방향이 일정하지 않아 구멍이 아니라
#                         **몸통 덩어리**(구멍을 닫힘으로 메운 것, 가로 291 px)가 화면 맨 아래에서 두 나사 선 사이에 들어오는 위치를 기준으로 한다
#                         (몸통 왼쪽 끝이 왼쪽 선, 오른쪽 끝이 오른쪽 선 근처). 방향(rz)은 날마다 레몬이 놓이는 방향에 따라 달라 매번 orient_check 로 확인한다.
#                         사진 results/kitting/hover_ref_lemon_20261202_035645/ 는 hover_lemon_20261202_035645/
#   strawberry (890, 910) 2026-12-02 hover (696.1, 98.2) 사용자 "ok". 초록 꼭지+분홍 몸통 덩어리, 구멍 중심 약 (890, 1005).
#                         사진 results/kitting/hover_ref_strawberry_20261202_020521/  (12-01 의 (821, 934) 는 다른 판정 방식이라 대체)
#   watermelon (901, 925) 2026-12-02 hover (572.9, 44.9) 사용자 "지금 모습이 최종". 구멍 중심 약 (905, 1010).
#                         사진 results/kitting/hover_ref_watermelon_20261202_014350/
# 여기 없는 재료는 아래 공식(오렌지·키위 2점)으로 추정한다 → 믿을 만하지 않으니 재료마다 사용자가 확인한 값을 넣어 간다.
REF_PX = {"orange": (834.0, 962.0), "kiwi": (881.0, 971.0), "strawberry": (890.0, 910.0), "blueberry": (851.0, 948.0),
          "grape": (832.0, 942.0), "watermelon": (901.0, 925.0), "starfruit": (860.0, 881.0), "pineapple": (856.0, 925.0),
          "dragonfruit": (885.0, 894.0), "lemon": (824.0, 890.0)}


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
    if (item or name) in HSV_ITEMS:   # 색 거리 마스크가 골판지·레몬과 붙는 재료는 채도 높은 색상 범위로 본다
        hlo, hhi, smin, vmin, *rest = HSV_ITEMS[item or name]
        smax = rest[0] if rest else 255
        hsv = cv2.cvtColor(color, cv2.COLOR_BGR2HSV)
        m = ((hsv[..., 0] >= hlo) & (hsv[..., 0] <= hhi) & (hsv[..., 1] >= smin) & (hsv[..., 1] <= smax)
             & (hsv[..., 2] >= vmin)).astype(np.uint8)
    if (item or name) == "strawberry":   # 딸기: 색 거리 기준이 조명에 안 맞아 못 찾았다. 초록 꼭지 + 분홍 몸통을 색상으로 본다 (12-02)
        hsv = cv2.cvtColor(color, cv2.COLOR_BGR2HSV)
        green = (hsv[..., 0] >= 55) & (hsv[..., 0] <= 90) & (hsv[..., 1] >= 120) & (hsv[..., 2] < 170)
        pink = ((hsv[..., 0] >= 160) | (hsv[..., 0] <= 8)) & (hsv[..., 1] >= 60) & (hsv[..., 2] >= 150)
        m = (green | pink).astype(np.uint8)
    if (item or name) == "lemon":   # 레몬: 윗면이 조명에 따라 L 218, b 133 까지 밝아져 기준 색(L 181~187, b 145)에서 벗어난다. 흰 물체(a≈128)·골판지는 빼고 밝은 크림색만 본다 (12-02)
        lab_ = cv2.cvtColor(color, cv2.COLOR_BGR2LAB).astype(float)
        m = ((lab_[..., 0] >= 170) & (lab_[..., 1] <= 123) & (lab_[..., 2] >= 129) & (lab_[..., 2] <= 152)
             & (F.cardboard_mask(color) == 0)).astype(np.uint8)
        m[:TOP_MIN_PX - 10] = 0
    m[:MIN_V_PX] = 0
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((9, 9), np.uint8))
    k = CLOSE_ITEM.get(item or name, 15)
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((k, k), np.uint8))
    n, _, st, ce = cv2.connectedComponentsWithStats(m)
    exp_u, exp_v = target_px(height_mm, item or name)
    best = None
    for i in range(1, n):
        area, width = int(st[i, cv2.CC_STAT_AREA]), int(st[i, cv2.CC_STAT_WIDTH])
        top = int(st[i, cv2.CC_STAT_TOP])
        if area < MIN_AREA_PX or not (WIDTH_PX[0] <= width <= WIDTH_MAX_ITEM.get(item or name, WIDTH_PX[1])) or top < TOP_MIN_PX:
            continue
        if abs(float(ce[i][0]) - exp_u) > NEAR_MAX_DU or abs(top - exp_v) > NEAR_MAX_DV:
            continue   # 있어야 할 자리에서 먼 덩어리는 다른 물체다 (12-02 블루베리 106 mm, 12-03 포도 93 mm 가 모두 이런 착각)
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
            x0, y0 = x, y
            import box_correct as B
            cam_ = B.CameraPose.from_handeye(he, np.asarray(xyz, float), np.asarray(rpy, float))
            z_ = B.FLOOR_Z + height_mm
            f_ = (cam_.point_at_z(tu, tv + 80, z_) - cam_.point_at_z(tu, tv, z_))[:2]
            r_ = (cam_.point_at_z(tu + 80, tv, z_) - cam_.point_at_z(tu, tv, z_))[:2]
            f_, r_ = f_ / np.linalg.norm(f_), r_ / np.linalg.norm(r_)
            for si, (df_, dr_) in enumerate(SEARCH_STEPS):
                sx, sy = (f_ * df_ + r_ * dr_).tolist()
                if (df_ or dr_) and np.hypot(df_, dr_) > MAX_MOVE_MM:
                    continue
                if df_ or dr_:
                    print(f"  [hover 재인식 {si + 1}/{len(SEARCH_STEPS)}] 못 찾음 → 근처로 옮겨 다시 찍음: ({x0 + sx:.1f}, {y0 + sy:.1f}) (처음 자리에서 앞쪽 {df_:+d}, 오른쪽 {dr_:+d} mm → 로봇 {sx:+.1f}, {sy:+.1f})")
                    P.run_tool(["nudge_tool", "to", f"--ax={x0 + sx:.1f}", f"--ay={y0 + sy:.1f}", f"--az={xyz[2]:.1f}", f"--arx={P.VERTICAL_RX}",
                                "--ary=0", f"--arz={yaw:.2f}", "--min-z=0", f"--max-travel={MAX_MOVE_MM + 10:.0f}"], "hover 근처 찾기", True, "approach")
                else:
                    print(f"  [hover 재인식 {si + 1}/{len(SEARCH_STEPS)}] 못 찾음 → 같은 자리에서 다시 찍음")
                color, depth, xyz, rpy = P.capture(f"hover_search{k}_{si}", logdir, settle_s=1.0, frames=3)
                seen = find_target(color, item, refs, height_mm, item)   # 먼 덩어리는 find_target 이 이미 뺀다
                if seen is not None:
                    x, y = x0 + sx, y0 + sy
                    print(f"  [hover 재인식 {si + 1}/{len(SEARCH_STEPS)}] 찾았습니다 → 이 자리({x:.1f}, {y:.1f}) 기준으로 맞춥니다")
                    runlog.vision("hover", "search_found", detail={"item": item, "offset_mm": [round(sx, 1), round(sy, 1)], "forward_right_mm": [df_, dr_]})
                    break
        if seen is None:
            runlog.vision("hover", "not_found", cause_code="HOVER_NOT_FOUND", detail={"item": item, "xy": [round(x, 1), round(y, 1)],
                                                                                    "photo": str(logdir / f"hover_check{k}.npz")})
            raise P.Stop(f"{item}: hover 화면에서 대상 재료가 안 보입니다 (근처 {len(SEARCH_STEPS)}곳에서 다시 찍어도 못 찾음). 내려가지 않습니다.",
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
