"""키트박스 사진 한 장에서 다섯 칸의 로봇 좌표와 빈 칸을 찾는다 (키팅 놓기 단계의 '칸 찾기').

LIMO 가 설 때마다 키트박스 위치가 조금씩 달라서(2026-11-27 → 11-28 에 x +35, y +47 mm) 고정 자세를 쓰지 않고
scan_kitbox_r 에서 찍은 사진으로 매번 찾는다.

방법 (2026-11-28 사용자와 정한 순서)
  1. scan_kitbox_r (빈손) 에서 찍은 컬러 영상의 경계선(Canny)을 거리 영상으로 만든다.
     깊이는 쓰지 않는다 (1280x720 에서 키트박스 쪽 유효 비율이 약 60% 로 칸 바닥이 비어 보인다).
  2. 실제 치수로 만든 박스 모델(칸막이 위 모서리, 긴 벽 안쪽 위 모서리)을 테두리 높이에 놓고 사진에 투영해,
     경계선과 가장 잘 겹치는 박스 위치 (x, y), 방향, 테두리 높이를 찾는다.
     칸 폭이 정해져 있어서(초록 끝부터 34/40/40/41/40 mm, 칸막이 3 mm) 몇 군데가 가려지거나 잘못 보여도 전체로 맞춘다.
  3. 칸 중심 = 박스 방향으로 이웃한 칸막이의 가운데, 가로로 두 긴 벽의 가운데.
  4. 빈 칸 판단: 칸 안쪽 색이 흰 박스 바닥이면 비었다고 본다 (채도·밝기). 흰 재료(용과)는 비었다고 잘못 볼 수 있다.

좌표: 박스 방향 단위 벡터 u (초록 끝 → 빨강 끝, 로봇 좌표 xy), 그에 수직인 n.
      origin = 초록 끝 벽 안쪽 면의 가운데 (테두리 높이). s = u 방향 거리, t = n 방향 거리 [mm].
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

import cv2
import numpy as np

# ---- 박스 치수 (키트박스 2, docs/kitbox/1000023840.jpg 스케치, 초록 끝부터) ----
SLOT_WIDTHS_MM = (34.0, 40.0, 40.0, 41.0, 40.0)
DIVIDER_MM = 3.0
INNER_WIDTH_GREEN_MM = 39.0     # 안쪽 폭: 초록 끝
INNER_WIDTH_RED_MM = 42.5       # 안쪽 폭: 빨강 끝

# ---- 찾는 범위 (LIMO 키팅 자리. 11-27/11-28 실제 값 둘레) ----
SEARCH_X = (440.0, 620.0)       # 초록 끝 안쪽 면 가운데 x
SEARCH_Y = (-800.0, -680.0)     #               y
SEARCH_THETA_DEG = (70.0, 110.0)  # 박스 방향 (초록 → 빨강) 이 로봇 +y(90°) 둘레

EDGE_TRUNC_PX = 12.0            # 경계선까지 거리를 이 값에서 자른다 (가려진 곳·재료 경계가 점수를 망치지 않게)
SAMPLE_MM = 2.0
WHITE_MAX_SAT = 60.0            # 박스 판(흰색)으로 볼 최대 채도
WHITE_MIN_VAL = 110.0           #                 최소 밝기
WHITE_WEIGHT = 1.0              # 점수 = 경계선 거리 + WHITE_WEIGHT * EDGE_TRUNC_PX * (흰색이 아닌 점 비율)
CAP_WEIGHT = 1.0                # 끝벽 윗면이 흰색이 아닌 비율에 주는 벌점 무게
RIM_Z_DEFAULT = 80.0            # 테두리 높이 [mm]. 사진으로는 정해지지 않아 상수로 둔다.
                                # 2026-11-28: 11-27 사진 두 장에서 넣은 칸 y 와 평균 1.3 mm 로 가장 잘 맞은 값 (실측 전 임시값)
EMPTY_MAX_SAT = 45.0            # 이보다 채도가 높은 픽셀은 재료 색으로 본다 (HSV S, 0~255)
ITEM_MIN_VAL = 80.0             # 이보다 어두운 픽셀은 재료 색으로 세지 않는다 (2026-11-28: 검은 바퀴를 재료로 봄)
OCCUPIED_MIN_FRAC = 0.35        # 칸 안쪽에서 재료 색 픽셀이 이 비율 이상이면 차 있음
OCCLUDED_MAX_VAL = 70.0         # 무채색이면서 이보다 어두우면 그리퍼(검정 손가락)로 본다
OCCLUDED_MIN_FRAC = 0.5         # 그런 픽셀이 이 비율 이상이면 가려짐(모름)


def boundaries() -> List[Tuple[float, float]]:
    """칸 경계 (s 시작, s 끝) — 초록 끝 벽 안쪽 면, 칸막이 4개(두께 3), 빨강 끝 벽 안쪽 면."""
    out = [(0.0, 0.0)]
    s = 0.0
    for i, w in enumerate(SLOT_WIDTHS_MM):
        s += w
        if i < len(SLOT_WIDTHS_MM) - 1:
            out.append((s, s + DIVIDER_MM))
            s += DIVIDER_MM
        else:
            out.append((s, s))
    return out


def slot_ranges() -> List[Tuple[float, float]]:
    """칸 k 의 안쪽 s 범위."""
    b = boundaries()
    return [(b[k][1], b[k + 1][0]) for k in range(len(SLOT_WIDTHS_MM))]


INNER_LEN_MM = boundaries()[-1][0]


def half_width(s: float) -> float:
    a = min(max(s / INNER_LEN_MM, 0.0), 1.0)
    return 0.5 * (INNER_WIDTH_GREEN_MM + a * (INNER_WIDTH_RED_MM - INNER_WIDTH_GREEN_MM))


def model_points() -> np.ndarray:
    """박스 좌표 (s, t) 의 모서리 점들: 칸 경계마다 가로선(면 둘 다), 긴 벽 안쪽 두 줄."""
    pts = []
    for s0, s1 in boundaries():
        for s in {s0, s1}:
            hw = half_width(s)
            for t in np.arange(-hw, hw + 1e-6, SAMPLE_MM):
                pts.append((s, t))
    for sign in (-1.0, 1.0):
        for s in np.arange(0.0, INNER_LEN_MM + 1e-6, SAMPLE_MM):
            pts.append((s, sign * half_width(s)))
    return np.array(pts, float)


MODEL = model_points()

END_CAP_MM = 12.0               # 끝벽 윗면 두께(실측 약 15 mm)보다 조금 안쪽만 본다


def end_cap_points() -> np.ndarray:
    """초록 끝벽 윗면 (흰 판). 칸 간격이 비슷해 모델이 칸 하나만큼 밀려도 경계선은 거의 그대로 겹치는데,
    그러면 끝벽 자리가 박스 밖(바퀴·LIMO 판)에 놓인다 → 흰색 검사로 걸러낸다 (2026-11-28 실제로 밀렸음)."""
    pts = []
    # 초록 끝만 쓴다: scan_kitbox_r 에서 빨강 끝은 그리퍼 몸체에 가려질 때가 많아(2026-11-28) 박스를 비틀어 버렸다.
    for s0, s1 in ((-END_CAP_MM, -2.0),):
        for s in np.arange(s0, s1 + 1e-6, SAMPLE_MM):
            hw = half_width(min(max(s, 0.0), INNER_LEN_MM))
            for t in np.arange(-hw, hw + 1e-6, SAMPLE_MM):
                pts.append((s, t))
    return np.array(pts, float)


CAPS = end_cap_points()

# 초록 끝벽 윗면의 초록 띠: 가로로 길쭉한 작은 덩어리 (2026-11-27/28 사진 4장: 폭 61~67, 높이 16~17, 넓이 700~770 px, 1920 기준).
# 바닥의 긴 초록 테이프(넓이 수천 px)·LIMO 의 둥근 초록 LED(채도 200 이상)와 모양으로 가른다.
# 박스가 비슷한 가로선이 있는 LIMO 판에 잘못 맞던 문제(2026-11-28)를 막는 기준점이다.
TAPE_AREA_PX = (400, 1400)
# 2026-12-03: 박스 초록 선은 색상 H 89~92 (11-27~12-03 사진 18장). 바닥 매트 79~83, 칸에 넣은 스타푸르트 36~40, 파란 LIMO 부품 97~100.
#   예전 범위(40~95)는 스타푸르트를 띠로 골라 박스를 한 칸 밀어 맞췄다 (경계선만으로는 한 칸 밀린 자리가 점수가 더 좋다: 3.55 vs 4.78 px).
#   비스듬히 보인 띠는 길쭉함이 2.3~2.5 라 예전 기준(2.5)에서 떨어졌다.
TAPE_HUE = (85, 95)
TAPE_MIN_ASPECT = 2.0
TAPE_MAX_SAT = 190
TAPE_S_MM = (-15.0, 0.0)        # 띠가 놓인 끝벽 윗면의 s 범위 (끝벽 두께 약 15 mm)
TAPE_T_MAX_MM = 25.0            # 끝벽 가운데에서 가로로 이 안 (띠가 한쪽으로 치우쳐 붙어 있다. 실측 t -18 ~ +3 mm)
                                # 2026-12-03: 40 이었을 때 1번 칸에 블루베리를 넣은 뒤 박스를 가로로 40 mm 밀어 맞췄다 (띠가 t +40 으로 벌점 0)
TAPE_WEIGHT = 2.0
TAPE_MAX_TRIES = 3              # 띠 후보를 이만큼까지 하나씩 맞춰 본다 (맞춤 한 번 약 1.5 초)
TAPE_ACCEPT_MM = 40.0            # 경계선·흰색으로 맞춘 박스의 초록 끝벽 자리에서 이 안에 있는 초록 덩어리만 띠로 본다


def green_tape_candidates(color: np.ndarray) -> List[Tuple[float, float]]:
    """초록 띠로 볼 수 있는 덩어리들의 중심 픽셀 (가장 길쭉한 것부터). 어느 것이 박스 띠인지는 박스를 맞춘 뒤에 정한다
    (2026-11-30: 바닥 매트의 초록 띠가 더 길쭉해서 그것을 박스 띠로 잘못 고르고 점수에 벌점 24 px 을 줬다)."""
    hsv = cv2.cvtColor(color, cv2.COLOR_BGR2HSV)
    m = ((hsv[..., 0] >= TAPE_HUE[0]) & (hsv[..., 0] <= TAPE_HUE[1]) & (hsv[..., 1] >= 70) & (hsv[..., 1] <= TAPE_MAX_SAT)
         & (hsv[..., 2] >= 50)).astype(np.uint8)
    n, _, st, cen = cv2.connectedComponentsWithStats(m)
    found = []
    for i in range(1, n):
        area, w, h = st[i, cv2.CC_STAT_AREA], st[i, cv2.CC_STAT_WIDTH], st[i, cv2.CC_STAT_HEIGHT]
        aspect = max(w, h) / max(1, min(w, h))
        if TAPE_AREA_PX[0] <= area <= TAPE_AREA_PX[1] and aspect >= TAPE_MIN_ASPECT:
            found.append((aspect, (float(cen[i][0]), float(cen[i][1]))))
    return [c for _, c in sorted(found, key=lambda f: -f[0])]


def find_green_tape(color: np.ndarray) -> Optional[Tuple[float, float]]:
    """초록 띠 중심 픽셀. 후보가 없으면 None, 여럿이면 가장 길쭉한 것 (박스 위치를 모를 때의 첫 추정)."""
    c = green_tape_candidates(color)
    return c[0] if c else None


@dataclass
class BoxFit:
    x: float
    y: float
    theta_deg: float
    rim_z: float
    score: float                     # 투영한 모서리 점에서 경계선까지 평균 거리 [px] (작을수록 잘 맞음)
    visible: float                   # 화면 안에 들어온 모서리 점 비율
    slots: List[Tuple[float, float]] = field(default_factory=list)   # 칸 중심 (x, y), 1번(초록 끝)부터
    occupied: List[Optional[bool]] = field(default_factory=list)
    slot_stats: List[dict] = field(default_factory=list)
    tape_uv: Optional[Tuple[float, float]] = None   # 찾은 초록 띠 (없으면 None: 박스를 잘못 맞출 위험이 크다)

    def u(self) -> np.ndarray:
        a = math.radians(self.theta_deg)
        return np.array([math.cos(a), math.sin(a)])

    def to_world(self, s, t) -> np.ndarray:
        u = self.u()
        n = np.array([-u[1], u[0]])
        s = np.asarray(s, float)[..., None]
        t = np.asarray(t, float)[..., None]
        return np.array([self.x, self.y]) + s * u + t * n

    def first_empty(self) -> Optional[int]:
        """비어 있는 첫 칸 번호 (1부터). 모르면(None) 건너뛰지 않고 그 칸에서 멈춘다."""
        for k, occ in enumerate(self.occupied):
            if occ is None:
                return None
            if not occ:
                return k + 1
        return None

    def summary(self) -> dict:
        return {"box_origin_xy": [round(self.x, 1), round(self.y, 1)], "theta_deg": round(self.theta_deg, 2),
                "rim_z": round(self.rim_z, 1), "score_px": round(self.score, 2), "visible": round(self.visible, 2),
                "slots": [[round(a, 1), round(b, 1)] for a, b in self.slots], "occupied": self.occupied,
                "green_tape_uv": None if self.tape_uv is None else [round(v, 1) for v in self.tape_uv],
                "first_empty": self.first_empty()}


def white_mask(color: np.ndarray) -> np.ndarray:
    hsv = cv2.cvtColor(color, cv2.COLOR_BGR2HSV)
    m = (hsv[..., 1] <= WHITE_MAX_SAT) & (hsv[..., 2] >= WHITE_MIN_VAL)
    # 모서리 점이 판 가장자리에 놓이므로 몇 픽셀 넓혀서 본다
    return cv2.dilate(m.astype(np.uint8), np.ones((7, 7), np.uint8)) > 0


def edge_distance(color: np.ndarray) -> np.ndarray:
    gray = cv2.cvtColor(color, cv2.COLOR_BGR2GRAY)
    gray = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(gray)
    gray = cv2.GaussianBlur(gray, (5, 5), 0)
    edges = cv2.Canny(gray, 30, 90)
    return cv2.distanceTransform(255 - edges, cv2.DIST_L2, 3).astype(np.float32)


def _project(cam, xyz: np.ndarray) -> np.ndarray:
    """로봇 좌표 점들 (N,3) → 픽셀 (N,2). 카메라 뒤는 nan."""
    pc = (xyz - cam.p) @ cam.R      # R 은 카메라 → 로봇
    k = cam.k
    with np.errstate(divide="ignore", invalid="ignore"):
        u = k["fx"] * pc[:, 0] / pc[:, 2] + k["cx"]
        v = k["fy"] * pc[:, 1] / pc[:, 2] + k["cy"]
    bad = pc[:, 2] <= 1.0
    u[bad] = np.nan
    v[bad] = np.nan
    return np.stack([u, v], 1)


def _tape_off(cam, x: float, y: float, th_deg: float, z: float, tape_uv: Tuple[float, float]) -> float:
    """초록 띠 픽셀이 박스 끝벽 윗면 칸(TAPE_S_MM, TAPE_T_MAX_MM)에서 얼마나 벗어나 있는지 [mm]. 안에 있으면 0."""
    tp = cam.point_at_z(tape_uv[0], tape_uv[1], z)[:2] - np.array([x, y])
    u = BoxFit(x, y, th_deg, z, 0.0, 0.0).u()
    ts, tt = float(tp @ u), float(tp @ np.array([-u[1], u[0]]))
    return max(TAPE_S_MM[0] - ts, ts - TAPE_S_MM[1], 0.0) + max(abs(tt) - TAPE_T_MAX_MM, 0.0)


def _score(dist: np.ndarray, cam, params, white: Optional[np.ndarray] = None,
           tape_uv: Optional[Tuple[float, float]] = None) -> Tuple[float, float]:
    x, y, th, z = params
    f = BoxFit(x, y, th, z, 0.0, 0.0)
    w = f.to_world(MODEL[:, 0], MODEL[:, 1])
    uv = _project(cam, np.column_stack([w, np.full(len(w), z)]))
    h, wd = dist.shape
    ok = np.isfinite(uv).all(1) & (uv[:, 0] >= 0) & (uv[:, 0] < wd - 1) & (uv[:, 1] >= 0) & (uv[:, 1] < h - 1)
    vis = ok.mean()
    if ok.sum() < 0.3 * len(MODEL):
        return 1e3, vis
    iu, iv = uv[ok, 0].astype(int), uv[ok, 1].astype(int)
    d = dist[iv, iu]
    # 화면 밖 점은 최대 거리로 친다 (화면 밖으로 박스를 밀어내 점수를 낮추지 못하게)
    total = np.minimum(d, EDGE_TRUNC_PX).sum() + EDGE_TRUNC_PX * (~ok).sum()
    score = total / len(MODEL)
    if white is not None:   # 박스 판은 흰색: 모서리 점·끝벽 윗면이 흰 곳에 놓이지 않으면 벌점
        score += WHITE_WEIGHT * EDGE_TRUNC_PX * (1.0 - white[iv, iu].mean()) * vis
        cw = f.to_world(CAPS[:, 0], CAPS[:, 1])
        cuv = _project(cam, np.column_stack([cw, np.full(len(cw), z)]))
        cok = np.isfinite(cuv).all(1) & (cuv[:, 0] >= 0) & (cuv[:, 0] < wd - 1) & (cuv[:, 1] >= 0) & (cuv[:, 1] < h - 1)
        if cok.mean() >= 0.5:   # 화면 안에 들어온 끝벽 점만 본다
            cap_white = white[cuv[cok, 1].astype(int), cuv[cok, 0].astype(int)].mean()
            score += CAP_WEIGHT * EDGE_TRUNC_PX * (1.0 - cap_white)
    if tape_uv is not None:   # 초록 띠가 초록 끝벽 윗면 위에 있어야 한다 (박스 좌표 s, t 로 본다)
        ds = _tape_off(cam, x, y, th, z, tape_uv)
        score += TAPE_WEIGHT * EDGE_TRUNC_PX * min(ds / 20.0, 1.0)
    return float(score), float(vis)


def fit_box(color: np.ndarray, cam, rim_z: float = RIM_Z_DEFAULT, coarse_mm: float = 6.0,
            coarse_deg: float = 3.0, prior: Optional[Tuple[float, float, float]] = None,
            window: Tuple[float, float] = (8.0, 4.0)) -> BoxFit:
    """박스 위치·방향을 찾는다 (테두리 높이는 rim_z 로 고정): 거친 격자 → 좋은 후보 몇 개에서 Nelder-Mead.

    초록 띠: 처음에는 가장 길쭉한 초록 덩어리를 띠로 보고 맞춘다. 맞춘 박스의 초록 끝벽 자리(TAPE_ACCEPT_MM) 밖이면
    박스 띠가 아니다 (2026-11-30: 바닥 매트의 초록 띠). 그러면 그 덩어리를 빼고, 박스 끝벽 자리에 있는 초록 덩어리가
    있으면 그것을 띠로, 없으면 띠 없이 다시 맞춘다."""
    from scipy.optimize import minimize

    dist, white = edge_distance(color), white_mask(color)
    cands = green_tape_candidates(color)
    # prior=(x, y, theta): 이전에 정상으로 찾은 박스 자리. 주면 그 둘레(window = ±mm, ±deg)에서만 찾는다.
    # (2026-12-02: 칸에 재료가 4개 들어가면 흰 칸 벽·재료 윤곽이 섞여 방향 68° 로 틀어졌다. LIMO·박스는 사이클 동안 움직이지 않는다.)
    if prior is not None:
        sx = (prior[0] - window[0], prior[0] + window[0]); sy = (prior[1] - window[0], prior[1] + window[0])
        sth = (prior[2] - window[1], prior[2] + window[1])
    else:
        sx, sy, sth = SEARCH_X, SEARCH_Y, SEARCH_THETA_DEG

    def solve(tape):
        def score3(p):
            return _score(dist, cam, (p[0], p[1], p[2], rim_z), white, tape)[0]

        grid = []
        cmm, cdeg = (2.0, 1.0) if prior is not None else (coarse_mm, coarse_deg)
        for th in np.arange(sth[0], sth[1] + 1e-6, cdeg):
            for x in np.arange(sx[0], sx[1] + 1e-6, cmm):
                for y in np.arange(sy[0], sy[1] + 1e-6, cmm):
                    grid.append((score3((x, y, th)), (x, y, th)))
        grid.sort(key=lambda g: g[0])
        best = None
        for _, p0 in grid[:8]:
            p0 = np.array(p0)
            simplex = np.vstack([p0, p0 + np.diag([coarse_mm, coarse_mm, coarse_deg]) * 0.5])
            r = minimize(score3, p0, method="Nelder-Mead",
                         options={"xatol": 0.2, "fatol": 0.005, "maxiter": 400, "initial_simplex": simplex})
            if best is None or r.fun < best[0]:
                best = (float(r.fun), r.x)
        return best

    # 후보마다 맞춰 보고, 띠가 맞춘 박스의 초록 끝벽 위에 놓인 것 중 점수가 가장 좋은 것을 쓴다.
    # (2026-12-03: 가장 길쭉한 후보 하나로만 맞추면, 바닥 매트 조각이 더 길쭉할 때 박스가 틀어졌다. 12-02 00:23 사진)
    tried = []
    for uv in cands[:TAPE_MAX_TRIES]:
        sc_t, p_t = solve(uv)
        if _tape_off(cam, p_t[0], p_t[1], p_t[2], rim_z, uv) <= TAPE_ACCEPT_MM:
            tried.append((sc_t, p_t, uv))
    if tried:
        sc, p, tape = min(tried, key=lambda t: t[0])
    else:
        sc, p = solve(None)                     # 박스 띠인 초록이 없다: 띠 없이 경계선·흰색으로만 맞춘다 (칸 번호가 밀릴 수 있다)
        near = [(_tape_off(cam, p[0], p[1], p[2], rim_z, uv), uv) for uv in cands]
        near = [c for c in near if c[0] <= TAPE_ACCEPT_MM]
        tape = None
        if near:                                # 박스 끝벽 자리에 있는 초록 덩어리가 따로 있으면 그것으로 다듬는다
            tape = min(near, key=lambda c: c[0])[1]
            sc, p = solve(tape)
    _, vis = _score(dist, cam, (p[0], p[1], p[2], rim_z))
    fit = BoxFit(float(p[0]), float(p[1]), float(p[2]), float(rim_z), sc, vis)
    fit.tape_uv = tape
    centres = [0.5 * (a + b) for a, b in slot_ranges()]
    fit.slots = [tuple(float(v) for v in fit.to_world(c, 0.0)) for c in centres]
    return fit


def judge_slots(color: np.ndarray, cam, fit: BoxFit, inset_mm: float = 8.0) -> None:
    """칸마다 안쪽(벽에서 inset_mm 떨어진 영역, 테두리 높이로 투영) 색을 보고 빈 칸인지 정한다.
    채도가 높으면(재료 색) 차 있음, 무채색이면 비어 있음 (그늘진 흰 바닥 포함).
    어둡고 무채색인 곳이 넓으면 그리퍼에 가려진 것으로 보고 None (모름). 화면에서 거의 안 보여도 None.
    한계: 흰 재료(용과)는 비었다고 볼 수 있다."""
    hsv = cv2.cvtColor(color, cv2.COLOR_BGR2HSV)
    h, w = color.shape[:2]
    fit.occupied, fit.slot_stats = [], []
    for s0, s1 in slot_ranges():
        ss, tt = np.meshgrid(np.arange(s0 + inset_mm, s1 - inset_mm + 1e-6, 1.5),
                             np.arange(-half_width(s0) + inset_mm, half_width(s0) - inset_mm + 1e-6, 1.5))
        wpt = fit.to_world(ss.ravel(), tt.ravel())
        uv = _project(cam, np.column_stack([wpt, np.full(len(wpt), fit.rim_z)]))
        ok = np.isfinite(uv).all(1) & (uv[:, 0] >= 0) & (uv[:, 0] < w) & (uv[:, 1] >= 0) & (uv[:, 1] < h)
        if ok.mean() < 0.5:
            fit.occupied.append(None)
            fit.slot_stats.append({"visible": round(float(ok.mean()), 2), "why": "화면 밖"})
            continue
        px = hsv[uv[ok, 1].astype(int), uv[ok, 0].astype(int)].astype(float)
        colored = ((px[:, 1] > EMPTY_MAX_SAT) & (px[:, 2] >= ITEM_MIN_VAL)).mean()   # 재료 색 픽셀 비율 (어두운 바퀴·그늘 제외)
        dark = ((px[:, 1] <= EMPTY_MAX_SAT) & (px[:, 2] < OCCLUDED_MAX_VAL)).mean()   # 그리퍼(검정·회색)
        stat = {"visible": round(float(ok.mean()), 2), "colored": round(float(colored), 2), "dark": round(float(dark), 2),
                "sat": round(float(np.median(px[:, 1])), 1), "val": round(float(np.median(px[:, 2])), 1)}
        if colored >= OCCUPIED_MIN_FRAC:
            fit.occupied.append(True)
        elif dark >= OCCLUDED_MIN_FRAC:
            fit.occupied.append(None)
            stat["why"] = "가려짐(어두운 무채색)"
        else:
            fit.occupied.append(False)
        fit.slot_stats.append(stat)


def find_slots(color: np.ndarray, cam, rim_z: float = RIM_Z_DEFAULT, prior=None) -> BoxFit:
    fit = fit_box(color, cam, rim_z, prior=prior)
    judge_slots(color, cam, fit)
    return fit


def draw(color: np.ndarray, cam, fit: BoxFit) -> np.ndarray:
    img = color.copy()
    pts = fit.to_world(MODEL[:, 0], MODEL[:, 1])
    uv = _project(cam, np.column_stack([pts, np.full(len(pts), fit.rim_z)]))
    for u, v in uv[np.isfinite(uv).all(1)].astype(int):
        cv2.circle(img, (u, v), 2, (0, 0, 255), -1)
    for k, (x, y) in enumerate(fit.slots):
        u, v = _project(cam, np.array([[x, y, fit.rim_z]]))[0]
        if np.isfinite(u):
            occ = fit.occupied[k] if k < len(fit.occupied) else None
            c = (0, 200, 0) if occ is False else (0, 0, 255) if occ else (0, 200, 255)
            cv2.circle(img, (int(u), int(v)), 10, c, 3)
            cv2.putText(img, str(k + 1), (int(u) + 12, int(v)), cv2.FONT_HERSHEY_SIMPLEX, 1.0, c, 2)
    return img
