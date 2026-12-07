"""[실험] 납작한 재료를 관찰 자세에서 그리퍼 rz 를 0/+90/180/-90° 바꿔 가며 찍는다 (2-view 면 구별용 데이터).
내려가지 않는다: 관찰 자세(TCP z LOOK_Z)에서만 움직인다. 재료를 만지지 않는다.
실행 (ros/vision, realsense2_camera 가 켜져 있고 manipulator/.env 를 불러온 셸, PYTHONNOUSERSITE=1):
  python3 kitting/two_view_collect.py                    # 계획만 (닿는지만 계산)
  python3 kitting/two_view_collect.py --confirm-motion   # 실제로 찍기
관찰: TCP z VIEW_Z, 재료를 화면 VIEW_PX 에 두고, 회전한 자세에서 어긋나면 최대 2번 다시 맞춘다.
결과: results/kitting/twoview_<날짜>/<재료>_<각도>.npz, scan.npz, plan.json"""
import argparse
import json
import sys
import time
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import pick_item as P  # noqa: E402
from handeye import HandEye  # noqa: E402
from settings import VisionSettings  # noqa: E402
from taught_poses import TaughtPoses  # noqa: E402

FLAT = [n for n, f in P.FRUITS.items() if f.get("flat")]
# 이 순서로 돌면 J6 이 한 방향으로만 감긴다 (115 → 25 → -65 → -155°). 180 → -90 으로 바로 가면 J6 -175° 한계에 닿는다 (2026-11-27).
TURNS = (-90, 0, 90, 180)
# 관찰 높이·화면 위치. 재료가 화면 아래(v 780)면 높이와 상관없이 수평에서 48° 아래로 본다 → 옆면(무늬 면)이 잘 안 보임.
# 화면 위쪽에 두고 낮게 가면 옆면이 더 정면으로 보인다. v 540 은 그리퍼 몸체에 가려 650 (약 42°). z 0: 그리퍼 끝이 가장 높은 재료보다 37 mm 위.
VIEW_Z = 0.0
VIEW_PX = (960.0, 650.0)
RECENTER_MM = 15.0
MAX_RECENTER = 2
COLOR_TH = 22.0      # 관찰 사진은 화이트밸런스가 바뀐다 (+0 파인애플 b 156 vs 기준 173, 거리 18). 가장 가까운 덩어리만 쓴다
MIN_BLOB_PX = 3000
MAX_DRIFT_MM = 40.0   # 첫 관찰 자리에서 이보다 멀리 따라가지 않는다 (2026-11-27 흰 용과 대신 흰 박스 벽을 따라가 90 mm 벗어남)


def view_offset(he, yaw: float, z: float = VIEW_Z) -> np.ndarray:
    """수직 자세 TCP (0, 0, z) 에서 화면 VIEW_PX 가 재료 윗면 근처에서 가리키는 곳 (TCP 기준)."""
    cam = P.B.CameraPose.from_handeye(he, [0.0, 0.0, z], [P.VERTICAL_RX, 0.0, yaw])
    return cam.point_at_z(VIEW_PX[0], VIEW_PX[1], P.B.FLOOR_Z + 30.0)[:2]


def locate(color, he, xyz, rpy, name, expect, refs):
    """관찰 사진에서 재료를 색으로 찾는다 (깊이 없이). z 0 에서는 재료까지 약 21 cm 라 D435 깊이가 40% 만 나온다
    (최소 거리 근처, 2026-11-27) → 바닥면·높이를 못 쓴다. 예상 위치를 화면에 투영해 가장 가까운 같은 색 덩어리를 고른다.
    돌려주는 uv 는 덩어리 중심 (재료 중간 높이로 본다)."""
    cam = P.B.CameraPose.from_handeye(he, xyz, rpy)
    lab = cv2.cvtColor(color, cv2.COLOR_BGR2LAB).astype(float)
    W = np.array([P.F.L_WEIGHT, 1.0, 1.0])
    ref = np.atleast_2d(refs[name])
    dist = np.min(np.sqrt((((lab[..., None, :] - ref[None, None]) * W) ** 2).sum(-1)), -1)
    m = ((dist < COLOR_TH) & (P.F.cardboard_mask(color) == 0)).astype(np.uint8)
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((7, 7), np.uint8))
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))
    n, L, st, ce = cv2.connectedComponentsWithStats(m)
    big = [i for i in range(1, n) if st[i, cv2.CC_STAT_AREA] > MIN_BLOB_PX]
    if not big:
        return None, cam
    e = np.array(cam.project([expect[0], expect[1], P.B.FLOOR_Z + P.FRUITS[name]["height"] / 2]))
    i = min(big, key=lambda i: np.hypot(*(ce[i] - e)))
    return {"uv": [round(float(ce[i][0]), 1), round(float(ce[i][1]), 1)], "area": int(st[i, cv2.CC_STAT_AREA]),
            "expected_uv": e.round(1).tolist()}, cam


def wrap(a: float) -> float:
    return (a + 180.0) % 360.0 - 180.0


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--confirm-motion", action="store_true")
    ap.add_argument("--only", nargs="*", choices=FLAT, help="이 재료만")
    a = ap.parse_args()
    s = VisionSettings.from_env()
    poses = TaughtPoses(s.pose_file)
    base = poses.tcp(P.SCAN_POSE)[1][2]
    out = P.F.results_dir() / time.strftime("twoview_%Y%m%d"); out.mkdir(parents=True, exist_ok=True)

    dj1 = abs(P.read_joints()[0] - poses.joints(P.SCAN_POSE)[0])
    if dj1 > P.FLIP_J1_DEG:
        raise SystemExit(f"팔 모양이 {P.SCAN_POSE} 와 다릅니다 (J1 차이 {dj1:.0f}°). pick_item --allow-flip 으로 먼저 옮기세요.")
    P.run_tool(["pose_tool", "goto", P.SCAN_POSE, "--auto-mode"], f"{P.SCAN_POSE} 로 이동", a.confirm_motion) \
        if a.confirm_motion else None
    color, depth, xyz, rpy = P.capture("scan", out)
    he0 = HandEye.load(s.handeye_path, width=color.shape[1])
    corr = P.B.correct(color, depth, P.B.CameraPose.from_handeye(he0, xyz, rpy), P.B.load_ref(), use_walls=False)
    he = corr.cam.to_handeye(xyz, rpy)
    print(f"카메라 보정: {corr.summary()}")
    refs = P.F.load_refs()
    plan = {"scan_tcp": [xyz, rpy], "base_rz": base, "items": {}}
    for name in (a.only or FLAT):
        found = [f for f in P.scan_find(color, depth, he, xyz, rpy, name, refs) if f["fruit"] == name and f["status"] in ("ok", "unsure")]
        if not found:
            print(f"{name:12s} 못 찾음"); continue
        xy = np.array(min(found, key=lambda f: (f["status"] != "ok", not f["hole"]))["xy"], float)
        views = []
        for t in TURNS:
            yaw = wrap(base + t)
            look = xy - view_offset(he, yaw)
            ok = P.reachable(look[0], look[1], VIEW_Z, yaw)
            views.append({"turn": t, "yaw": round(yaw, 2), "look": look.round(1).tolist(), "reachable": ok})
        plan["items"][name] = {"xy": xy.round(1).tolist(), "views": views}
        print(f"{name:12s} xy {xy.round(1).tolist()}  " + "  ".join(f"{v['turn']:+4d}°:{'O' if v['reachable'] else 'X'}" for v in views))
    (out / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=1))
    if not a.confirm_motion:
        print(f"계획만. 저장: {out}/plan.json"); return

    try:
        for name, it in plan["items"].items():
            todo = [v for v in it["views"] if v["reachable"] and not (out / f"{name}_{v['turn']:+d}.npz").exists()]
            if not todo:
                continue
            P.run_tool(["pose_tool", "goto", P.SCAN_POSE, "--auto-mode"], "손목 풀기 (scan 자세)", True)
            for v in todo:
                look = np.array(v["look"], float)
                track = np.array(it["xy"], float)   # 다시 맞출 때는 직전에 본 자리 근처 덩어리를 고른다 (레몬이 옆 노란 재료로 번갈아 튐, 2026-11-27)
                tag = f"{name}_{v['turn']:+d}"
                for k in range(MAX_RECENTER + 1):
                    print(f"[{tag} #{k}] TCP ({look[0]:.1f}, {look[1]:.1f}, z {VIEW_Z:.0f}) rz {v['yaw']}")
                    P.run_tool(["tray_pick_tool", "approach", f"--x={look[0]:.1f}", f"--y={look[1]:.1f}",
                                f"--yaw={v['yaw']:.2f}", f"--hover-clear={VIEW_Z - P.B.FLOOR_Z:.1f}"], "관찰 자세", True)
                    color, depth, lxyz, lrpy = P.capture(tag, out, settle_s=1.5)
                    seen, cam = locate(color, he, lxyz, lrpy, name, track, refs)
                    if seen is None:
                        print("  재료를 못 찾음 → 이 사진 그대로 둠"); break
                    # 화면에서 본 위치와 원하는 화면 위치의 차이만큼 옮긴다 (손-눈 오차는 두 점에 같이 들어가 대부분 지워진다)
                    zt = P.B.FLOOR_Z + P.FRUITS[name]["height"] / 2
                    d = cam.point_at_z(*seen["uv"], zt)[:2] - cam.point_at_z(*VIEW_PX, zt)[:2]
                    track = cam.point_at_z(*seen["uv"], zt)[:2]
                    print(f"  보임 uv {seen['uv']} (예상 {seen['expected_uv']}), 가운데까지 {np.linalg.norm(d):.1f} mm")
                    if np.linalg.norm(d) < RECENTER_MM or k == MAX_RECENTER:
                        break
                    if np.linalg.norm(look + d - np.array(v["look"])) > MAX_DRIFT_MM:
                        print(f"  첫 자리에서 {MAX_DRIFT_MM:.0f} mm 넘게 벗어남 → 다른 물체로 보고 따라가지 않음"); break
                    if not P.reachable(look[0] + d[0], look[1] + d[1], VIEW_Z, v["yaw"]):
                        print("  옮길 자리에 닿지 않음 → 이 사진 그대로 둠"); break
                    look = look + d
    finally:
        P.run_tool(["pose_tool", "goto", P.SCAN_POSE, "--auto-mode"], f"{P.SCAN_POSE} 로 복귀", True)
    print(f"끝. 저장: {out}")


if __name__ == "__main__":
    try:
        main()
    except P.Stop as e:
        print(f"[멈춤] {e}"); sys.exit(1)
