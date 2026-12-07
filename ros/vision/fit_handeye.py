#!/usr/bin/env python3
"""calib_motion.py 로 모은 자료에서 카메라 방향(손목 대비 회전)을 구하고 과일의 로봇 좌표를 계산한다.

원리: 팔이 평행 이동만 하면 카메라 방향이 안 변한다. 과일 f 가 카메라 좌표로 a_i 에 보일 때
  R·a_i + p_i = Q_f  (R: 카메라→로봇 회전, p_i: 그때 TCP 위치, Q_f: 과일 위치에서 상수를 뺀 값)
이 모든 i 에서 같아야 하므로, 과일별 평균을 뺀 값으로 R 을 Kabsch(SVD)로 푼다.
절대 위치는 상수 c 가 정한다: P_f = Q_f + c. c 는 손가락 끝을 과일에 대 본 점으로 구한다 (--touch).

사용:
  python3 fit_handeye.py scan_top                          # 회전 맞춤과 잔차만 출력
  python3 fit_handeye.py scan_top --touch white -727.3 54.4  # 하양 위에 손가락 끝을 댄 TCP x y
"""
import json
import sys
from pathlib import Path

import numpy as np

from settings import VisionSettings

# 카메라 축(오른쪽, 아래, 앞)이 로봇 축과 맺는 대략적 관계. 시험 이동에서 얻은 초기값이다.
R0 = np.array([[0, -1, 0], [-1, 0, 0], [0, 0, -1]], float)


def cam_point(k: dict, u: float, v: float, depth_mm: float) -> np.ndarray:
    return depth_mm * np.array([(u - k["cx"]) / k["fx"], (v - k["cy"]) / k["fy"], 1.0])


def kabsch(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """R x_k ≈ y_k 를 최소화하는 회전."""
    u, _, vt = np.linalg.svd(y.T @ x)
    d = np.sign(np.linalg.det(u @ vt))
    return u @ np.diag([1, 1, d]) @ vt


def save_handeye(name, r_bc, k, data, argv):
    """--touch 점(--touch 를 여러 번 쓸 수 있음)의 평균으로 카메라 오프셋을 정해 handeye.json 으로 저장한다.

    카메라 z 오프셋은 바닥 깊이로 정한다: 갈색 바닥 픽셀을 로봇 좌표로 바꿔 보면 바닥 높이(--floor-z)가 나와야 한다.
    """
    import cv2
    from handeye import HandEye, rpy_to_matrix
    from detect_fruits import color_masks

    results = VisionSettings.from_env().results_dir
    touches = [(argv[i + 1], float(argv[i + 2]), float(argv[i + 3])) for i, a in enumerate(argv) if a == "--touch"]
    floor_z = float(argv[argv.index("--floor-z") + 1]) if "--floor-z" in argv else -59.9
    ref = argv[argv.index("--ref") + 1] if "--ref" in argv else "check_top"  # 과일 위치가 보정 때와 같은 사진
    first = data["samples"][0]
    tcp_xyz, tcp_rpy = np.array(first["tcp"]["xyz"]), first["tcp"]["rpy"]

    bgr = cv2.imread(str(results / f"{ref}_color.png"))
    depth = np.load(results / f"{ref}_depth.npy")
    masks = color_masks(bgr)
    fruit = np.zeros(bgr.shape[:2], np.uint8)
    for m in masks.values():
        fruit |= m
    fruit = cv2.dilate(fruit, np.ones((41, 41), np.uint8))
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    brown = cv2.morphologyEx(cv2.inRange(hsv, (12, 60, 70), (24, 160, 190)), cv2.MORPH_OPEN, np.ones((7, 7), np.uint8))
    n_lab, lab, stats, _ = cv2.connectedComponentsWithStats(brown)  # 틀 밖 나무 책상은 빼고 틀 바닥 덩어리만 쓴다
    tray = (lab == 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))).astype(np.uint8) * 255
    tray = cv2.erode(tray, np.ones((25, 25), np.uint8))  # 벽 가장자리 제외
    floor = (tray > 0) & (fruit == 0) & (depth > 0)
    ys, xs = np.nonzero(floor)
    sel = np.random.default_rng(0).choice(len(xs), min(4000, len(xs)), replace=False)
    pts = np.array([R_cam_to_base(r_bc, k, xs[i], ys[i], depth[ys[i], xs[i]]) for i in sel]) + tcp_xyz
    print(f"바닥 픽셀 {len(sel)}개: 로봇 z(상수 제외) 중앙값 {np.median(pts[:, 2]):.1f}, 표준편차 {pts[:, 2].std():.1f} mm")
    # 과일 위치 Q(상수 제외)는 보정 때와 같은 배치의 사진으로 다시 구한다.
    from detect_fruits import detect
    found = detect(bgr, depth)
    q = {f: R_cam_to_base(r_bc, k, b.cx, b.cy, b.depth_mm) + tcp_xyz for f, b in found.items()}
    cs = np.array([[tx, ty] - q[f][:2] for f, tx, ty in touches])
    c_xy = cs.mean(0)
    c_z = floor_z - np.median(pts[:, 2])
    c = np.array([c_xy[0], c_xy[1], c_z])
    print(f"touch 점 {len(touches)}개의 c(xy) 흩어짐: {np.round(cs.std(0), 1)} mm, c = {np.round(c, 1)}")
    r_bt = rpy_to_matrix(*tcp_rpy)
    he = HandEye(r_bt.T @ r_bc, r_bt.T @ c, k)
    he.save(note=f"{name} 에서 구함. touch {[t[0] for t in touches]}, floor_z {floor_z}")
    print("저장: handeye.json  t_c(TCP 기준 카메라 위치) =", np.round(he.t_c, 1))


def R_cam_to_base(r_bc, k, u, v, depth_mm):
    return r_bc @ (depth_mm * np.array([(u - k["cx"]) / k["fx"], (v - k["cy"]) / k["fy"], 1.0]))


def main():
    name = sys.argv[1] if len(sys.argv) > 1 else "scan_top"
    data = json.loads((VisionSettings.from_env().results_dir / f"calib_{name}.json").read_text())
    k = data["intrinsics"]
    obs = {}  # 과일 -> [(a_i, p_i)]
    for s in data["samples"]:
        p = np.array(s["tcp"]["xyz"], float)
        for fruit, o in s["fruits"].items():
            if o["depth_mm"] == o["depth_mm"] and o["depth_mm"] > 0:  # nan 제외
                obs.setdefault(fruit, []).append((cam_point(k, o["u"], o["v"], o["depth_mm"]), p))
    xs, ys = [], []
    for fruit, rows in obs.items():
        if len(rows) < 3:
            continue
        a = np.array([r[0] for r in rows]); p = np.array([r[1] for r in rows])
        xs.append(a - a.mean(0)); ys.append(-(p - p.mean(0)))
    x, y = np.vstack(xs), np.vstack(ys)
    R = kabsch(x, y)
    res = np.linalg.norm((R @ x.T).T - y, axis=1)
    print(f"과일 {sorted(obs)}, 관측 {len(x)}개")
    print("카메라→로봇 회전 R =\n", np.round(R, 4))
    print(f"맞춤 잔차: 평균 {res.mean():.2f} mm, 최대 {res.max():.2f} mm  (처음 짐작 R0 와의 차이 {np.degrees(np.arccos(np.clip((np.trace(R0.T @ R) - 1) / 2, -1, 1))):.1f}°)")
    q = {}  # 과일 -> 상수를 뺀 로봇 위치
    for fruit, rows in obs.items():
        q[fruit] = np.mean([R @ r[0] + r[1] for r in rows], axis=0)
        spread = np.std([R @ r[0] + r[1] for r in rows], axis=0)
        print(f"{fruit:7s} Q = {np.round(q[fruit], 1)}   위치 흩어짐 σ(mm) = {np.round(spread, 1)}")
    out = {"R": R.tolist(), "Q": {f: v.tolist() for f, v in q.items()}}
    if "--touch" in sys.argv:
        i = sys.argv.index("--touch")
        fruit, tx, ty = sys.argv[i + 1], float(sys.argv[i + 2]), float(sys.argv[i + 3])
        c = np.array([tx, ty]) - q[fruit][:2]
        out["c_xy"] = c.tolist()
        print(f"\n절대 보정 c(xy) = {np.round(c, 1)} mm  (기준 과일: {fruit})")
        for fr, v in q.items():
            print(f"{fr:7s} 로봇 좌표 xy = ({v[0] + c[0]:8.1f}, {v[1] + c[1]:8.1f})")
    (Path(VisionSettings.from_env().results_dir) / f"handeye_{name}.json").write_text(json.dumps(out, indent=1))
    if "--save" in sys.argv:
        save_handeye(name, R, k, data, sys.argv)


if __name__ == "__main__":
    main()
