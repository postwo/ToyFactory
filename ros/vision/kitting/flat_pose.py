"""[실험] 관찰 사진 → 납작한 재료의 무늬 면 법선 각도(손가락 닫힘 방향) + 법선 방향 중심.

2026-11-26 정답 있는 사진 28장(results/kitting/closeup_·lookset_·orient_check_20261126, git 에 없음)으로 본 성능:
  - 무늬 없는 면이 카메라를 볼 때 각도 오차 0~3° (스타프루트 5~7°)
  - 무늬 면과 무늬 없는 면 구별(무늬 점수)이 안 된다: 키위가 비스듬하면 90° 틀린다 → 다음 단계: 팀원 YOLO 로 판단
  - 법선 방향 중심은 실제보다 -3~-6 mm 치우침 (옆 재료가 섞이면 -26 mm)
손가락 닫힘 방향 = 그리퍼 rz + 180°. 그래서 잡을 rz = 법선 각도 - 180 (180° 주기).
평가: python3 kitting/flat_pose_eval.py   관찰+hover 확인: python3 kitting/orient_check.py <재료> <x> <y> --confirm-motion
"""
# 1) 재료 영역 = 색 ∩ 바닥보다 높은 곳(부풀림) − 골판지
# 2) 아래 테두리(열마다 가장 아래 픽셀)에서 직선 2개까지 찾는다 (비스듬하면 면 2개가 보인다)
# 3) 각 직선 위쪽 띠에 무늬가 있는지 본다. 무늬 없는 면의 테두리 = 법선 방향. 무늬 면 테두리면 +90°
# 4) 법선 방향 중심 = 재료 3D 점(높이 5 mm 이상, 영역 안)을 법선에 투영한 2~98% 구간의 가운데
import sys, json, numpy as np, cv2
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent)); sys.path.insert(0, str(HERE))
import find_items as F, box_correct as B
from handeye import HandEye
from settings import VisionSettings
s = VisionSettings.from_env()
REFS = F.load_refs(); W = np.array([F.L_WEIGHT, 1.0, 1.0])
TH = 16.0
PAT_DE = 10.0

def ransac_line(P, iters=300, tol=2.5, min_len=20):
    best = None; rng = np.random.default_rng(0)
    if len(P) < 10: return None
    for _ in range(iters):
        a, b = P[rng.choice(len(P), 2, replace=False)]
        dv = b - a; n = np.hypot(*dv)
        if n < min_len: continue
        nv = np.array([-dv[1], dv[0]]) / n
        inl = np.abs((P - a) @ nv) < tol
        if best is None or inl.sum() > best.sum(): best = inl
    if best is None: return None
    Q = P[best]; c = Q.mean(0); _, _, vt = np.linalg.svd(Q - c); v = vt[0]
    t = (Q - c) @ v
    return c + v * t.min(), c + v * t.max(), best

def pattern_score(lab, mask, p1, p2):
    """테두리 p1-p2 위쪽 띠(10~45 px)의 재료 픽셀 중 띠 중앙색과 많이 다른 비율."""
    h, w = mask.shape
    poly = np.array([p1, p2, p2 + [0, -45], p1 + [0, -45]], np.int32)
    band = np.zeros_like(mask, np.uint8); cv2.fillConvexPoly(band, poly, 1)
    off = np.array([p1, p2, p2 + [0, -10], p1 + [0, -10]], np.int32); cv2.fillConvexPoly(band, off, 0)
    sel = (band > 0) & mask
    if sel.sum() < 150: return None
    px = lab[sel]; med = np.median(px, 0)
    d = np.sqrt((((px - med) * W) ** 2).sum(1))
    return float((d > PAT_DE).mean())

def analyze(npz, name, near_px=(960, 780)):
    d = np.load(npz); color, depth = d["color"], d["depth"]; xyz, rpy = list(d["tcp_xyz"]), list(d["tcp_rpy"])
    he0 = HandEye.load(s.handeye_path, width=color.shape[1])
    cam0 = B.CameraPose.from_handeye(he0, xyz, rpy)
    try: cam = B.correct(color, depth, cam0, B.load_ref(), use_walls=False).cam
    except RuntimeError: cam = cam0
    pts = F.camera_points(depth, cam.k, 1); P3 = pts @ cam.R.T + cam.p
    hz = np.nan_to_num(P3[..., 2] - B.FLOOR_Z, nan=0.0)
    raised = cv2.dilate((hz > 4).astype(np.uint8), np.ones((25, 25), np.uint8)) > 0
    lab = cv2.cvtColor(color, cv2.COLOR_BGR2LAB).astype(float)
    ref = np.atleast_2d(REFS[name])
    dist = np.min(np.sqrt((((lab[..., None, :] - ref[None, None]) * W) ** 2).sum(-1)), -1)
    m = ((dist < TH) & (F.cardboard_mask(color) == 0) & raised).astype(np.uint8)
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))
    n, L, st, ce = cv2.connectedComponentsWithStats(m)
    big = [i for i in range(1, n) if st[i, 4] > 3000]
    if not big: return None
    i = min(big, key=lambda i: np.hypot(*(ce[i] - np.array(near_px))))
    mask = L == i
    # 무늬까지 포함한 재료 전체 영역 (구멍·무늬 픽셀은 색이 달라 빠지므로 채운다)
    cnts, _ = cv2.findContours(mask.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    full = np.zeros(mask.shape, np.uint8); cv2.drawContours(full, cnts, -1, 1, -1); full = full > 0
    ys, xs = np.nonzero(full); low = {}
    for x, y in zip(xs, ys):
        if y > low.get(x, -1): low[x] = y
    E = np.array(sorted(low.items()), float)
    segs = []
    rest = E
    for _ in range(2):
        r = ransac_line(rest)
        if r is None: break
        p1, p2, inl = r
        if inl.sum() < 40: break
        segs.append((p1, p2, int(inl.sum())))
        rest = rest[~inl]
    res = []
    for p1, p2, k in segs:
        q1 = cam.point_at_z(p1[0], p1[1], B.FLOOR_Z)[:2]; q2 = cam.point_at_z(p2[0], p2[1], B.FLOOR_Z)[:2]
        ang = np.degrees(np.arctan2(*(q2 - q1)[::-1])) % 180
        res.append({"ang": ang, "len": float(np.hypot(*(q2 - q1))), "n": k, "pattern": pattern_score(lab, full, p1, p2),
                    "px": [p1.round().tolist(), p2.round().tolist()]})
    # 고르기: 무늬 점수가 낮은 테두리. 하나뿐이면 무늬 점수가 높을 때 +90
    PAT = 0.12
    cand = [r for r in res if r["pattern"] is not None]
    if not cand: return {"segs": res}
    plain = min(cand, key=lambda r: r["pattern"])
    normal = plain["ang"] if plain["pattern"] < PAT else (plain["ang"] + 90) % 180
    # 법선 방향 중심
    sel = full & (hz > 5) & np.isfinite(P3[..., 0])
    Q = P3[sel][:, :2]
    nv = np.array([np.cos(np.radians(normal)), np.sin(np.radians(normal))])
    proj = Q @ nv
    lo, hi = np.percentile(proj, [2, 98])
    return {"segs": res, "normal": normal, "plain_pattern": plain["pattern"], "extent": hi - lo,
            "c_normal": (lo + hi) / 2, "nv": nv.tolist(), "mask": full}
