#!/usr/bin/env python3
"""새 작업박스 자리(scan_workbox)에서 손-눈 보정(handeye.json)을 다시 구한다.

팀 방식(README "보정을 다시 구하는 순서")을 그대로 따르고, 과일 관측만 find_items 로 바꿨다.
  - 팔 움직임·TCP 읽기: calib_motion.py (nudge_tool, pose_tool 호출. 기준 자세 주변 x, y ±40 mm, z ±30 mm 13자리)
  - 회전 맞춤: fit_handeye.py 의 Kabsch (팔이 평행 이동만 하면 카메라 방향이 안 변한다)
  - 기준점: 재료의 구멍 중심 (가장 또렷하고 손가락 끝을 대기 쉽다). 깊이로 찾은 재료만 쓴다.
  - 절대 위치: xy 는 손가락 끝을 구멍에 대 본 TCP, z 는 작업박스 바닥 높이(--floor-z, 기본 -60).

순서 (realsense2_camera 노드가 켜져 있고 팔이 scan_workbox 에 있어야 함):
  1. python3 kitting/calib_workbox.py collect --confirm-motion   # 팔이 움직인다. 재료를 건드리지 않는다
  2. python3 kitting/calib_workbox.py fit                         # 회전 맞춤 잔차와 재료별 위치 확인
  3. 밀리지 않는 큐브 두 개의 구멍에 손가락 끝을 대 보고 pose_tool show 로 TCP x, y 를 읽는다
  4. python3 kitting/calib_workbox.py fit --touch dragonfruit <x> <y> --touch pineapple <x> <y> --save
     (기존 handeye.json 은 results/kitting/handeye_backup_<시각>.json 으로 남긴다)

손가락 끝을 대면 재료가 밀려 위치가 틀어질 수 있다 (2026-11-25: 블루베리에서 x 15 mm 어긋남).
그때는 닿지 않게 재료 바로 위로 그리퍼를 맞춘 TCP 와 카메라가 구한 위치의 차이만큼 카메라 위치를 옮긴다:
  python3 kitting/calib_workbox.py shift --dx=<실제-계산 x> --dy=<실제-계산 y> [--dz=<mm>]

카메라가 본 작업박스 바닥이 기울어 보이면(실제 바닥은 평평) 회전을 바로잡는다. 손가락 끝을 바닥에 댄 점 2개 이상과,
닿지 않게 재료 바로 위에 맞춘 점 1개(재료 종류와 그때 TCP x, y)를 준다. 사진은 scan_workbox 에서 찍은 npz:
  python3 kitting/calib_workbox.py level results/kitting/workbox_03.npz --floor 549.7 -16.4 -72.5 --floor 750.5 -103.5 -71.3 \
      --ref blueberry 598.9 -28.3 [--save]
"""
import json
import shutil
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
VISION = HERE.parent
sys.path.insert(0, str(VISION))
sys.path.insert(0, str(HERE))

import find_items as F  # noqa: E402
from handeye import HandEye, rpy_to_matrix  # noqa: E402
from settings import VisionSettings  # noqa: E402

ANCHOR = "scan_workbox"


def observe(stream, hand_eye, refs) -> dict:
    """지금 화면에서 깊이로 찾은 재료의 구멍 중심 (u, v, 깊이)."""
    time.sleep(1.0)                                    # 움직임이 가라앉도록
    stream._depth_buffer.clear()
    while len(stream._depth_buffer) < 5:
        stream.spin_once(0.05)
    for _ in range(3):
        stream.spin_once(0.05)
    ds = np.stack(list(stream._depth_buffer)).astype(float)
    ds[ds == 0] = np.nan
    with np.errstate(all="ignore"):
        depth = np.nan_to_num(np.nanmedian(ds, 0)).astype(np.uint16)
    color = stream.color.copy()
    # TCP 는 관측에 쓰지 않는다 (카메라 좌표만 필요). 형식상 0 을 넘긴다.
    items, _ = F.detect(color, depth, hand_eye, [0, 0, 0], [0, 0, 0], refs)
    out = {}
    for it in items:
        if it.status != "ok" or it.notes or not it.hole_visible or it.fruit in out:
            continue
        out[it.fruit] = {"u": it.hole_px[0], "v": it.hole_px[1], "depth_mm": it.cam_z_mm, "area": it.area_px}
    return out, color, depth


def collect() -> None:
    if "--confirm-motion" not in sys.argv:
        raise SystemExit("팔이 움직입니다. 주변을 확인하고 --confirm-motion 을 붙여 다시 실행하세요.")
    import rclpy
    import calib_motion as CM
    from camera_stream import CameraStream
    settings = VisionSettings.from_env()
    rclpy.init()
    stream = CameraStream(settings, buffer_size=5)
    refs = F.load_refs()
    samples, at, intr = [], (0, 0, 0), None
    out = settings.results_dir / f"calib_{ANCHOR}.json"
    try:
        while not stream.has_frames():
            stream.spin_once(0.2)
        intr = CM.get_intrinsics(stream)
        hand_eye = HandEye(np.eye(3), np.zeros(3), intr)
        for i, target in enumerate(CM.PATH):
            CM.move_by(ANCHOR, [t - a for t, a in zip(target, at)])
            at = target
            tcp = CM.read_tcp()
            obs, color, depth = observe(stream, hand_eye, refs)
            samples.append({"offset": list(target), "tcp": tcp, "fruits": obs})
            if i == 0:
                np.savez_compressed(F.results_dir() / "calib_anchor.npz", color=color, depth=depth, pose=ANCHOR,
                                    tcp_xyz=tcp["xyz"], tcp_rpy=tcp["rpy"])
            print(f"offset {target}  TCP {tcp['xyz']}  구멍 {len(obs)}개 {sorted(obs)}", flush=True)
    finally:
        out.write_text(json.dumps({"anchor": ANCHOR, "intrinsics": intr, "samples": samples}, indent=1))
        print(f"저장: {out}")
        stream.destroy_node()
        rclpy.shutdown()


def fit() -> None:
    import fit_handeye as FH
    settings = VisionSettings.from_env()
    data = json.loads((settings.results_dir / f"calib_{ANCHOR}.json").read_text())
    k = data["intrinsics"]
    obs = {}
    for s in data["samples"]:
        p = np.array(s["tcp"]["xyz"], float)
        for fruit, o in s["fruits"].items():
            if o["depth_mm"] > 0:
                obs.setdefault(fruit, []).append((FH.cam_point(k, o["u"], o["v"], o["depth_mm"]), p))
    xs, ys = [], []
    for rows in obs.values():
        if len(rows) < 3:
            continue
        a = np.array([r[0] for r in rows])
        p = np.array([r[1] for r in rows])
        xs.append(a - a.mean(0))
        ys.append(-(p - p.mean(0)))
    x, y = np.vstack(xs), np.vstack(ys)
    r_bc = FH.kabsch(x, y)
    res = np.linalg.norm((r_bc @ x.T).T - y, axis=1)
    print(f"재료 {len(obs)}종, 관측 {len(x)}개, 맞춤 잔차 평균 {res.mean():.2f} mm, 최대 {res.max():.2f} mm")
    q = {}
    for fruit, rows in sorted(obs.items()):
        pts = np.array([r_bc @ r[0] + r[1] for r in rows])
        q[fruit] = pts.mean(0)
        print(f"  {fruit:12s} 관측 {len(rows):2d}  Q(상수 제외) {np.round(q[fruit], 1)}  흩어짐 σ {np.round(pts.std(0), 1)} mm")

    # 바닥 기울기 확인: 기준 자세 사진의 골판지 바닥 평면 법선이 로봇 z 와 이루는 각
    anchor = np.load(F.results_dir() / "calib_anchor.npz")
    he_tmp = HandEye(np.eye(3), np.zeros(3), k)
    _, dbg = F.detect(anchor["color"], anchor["depth"], he_tmp, [0, 0, 0], [0, 0, 0], {})
    n_cam = np.array(dbg["plane_n"])
    n_base = r_bc @ n_cam
    print(f"바닥 법선(로봇 좌표) {np.round(n_base, 3)}  기울기 {np.degrees(np.arccos(abs(n_base[2]))):.1f}° (정상 약 1°)")

    argv = sys.argv
    touches = [(argv[i + 1], float(argv[i + 2]), float(argv[i + 3])) for i, a in enumerate(argv) if a == "--touch"]
    if not touches:
        print("\n다음: 큐브 두 개의 구멍에 손가락 끝을 대고 TCP x, y 를 읽어 --touch <종류> <x> <y> 로 넘긴다.")
        return
    floor_z = float(argv[argv.index("--floor-z") + 1]) if "--floor-z" in argv else -60.0
    tcp_xyz = np.array(anchor["tcp_xyz"], float)
    tcp_rpy = [float(v) for v in anchor["tcp_rpy"]]
    # 바닥 z: 기준 사진의 바닥 평면 위 점(카메라 원점에서 평면에 내린 수선의 발)을 로봇 좌표로
    foot = -dbg["plane_d"] * n_cam
    floor_q = r_bc @ foot + tcp_xyz
    cs = []
    for fruit, tx, ty in touches:
        if fruit not in q:
            raise SystemExit(f"{fruit} 는 관측에 없습니다. 있는 것: {sorted(q)}")
        cs.append(np.array([tx, ty]) - q[fruit][:2])
    cs = np.array(cs)
    c = np.array([cs[:, 0].mean(), cs[:, 1].mean(), floor_z - floor_q[2]])
    print(f"touch {len(touches)}개 c(xy) 흩어짐 {np.round(cs.std(0), 1)} mm, c = {np.round(c, 1)}")
    for fruit, v in sorted(q.items()):
        print(f"  {fruit:12s} 구멍 로봇 좌표 {np.round(v + c, 1)}")
    if "--save" not in argv:
        print("\n저장하려면 --save 를 붙인다.")
        return
    old = json.loads(settings.handeye_path.read_text())
    backup = F.results_dir() / time.strftime("handeye_backup_%Y%m%d_%H%M%S.json")
    shutil.copy(settings.handeye_path, backup)
    r_bt = rpy_to_matrix(*tcp_rpy)
    # handeye.json 의 기본 내부값은 848 폭 기준이다. 회전·위치는 해상도와 무관하니 기본 내부값은 그대로 둔다.
    he = HandEye(r_bt.T @ r_bc, r_bt.T @ c, old["intrinsics"])
    he.save(settings.handeye_path,
            note=f"{ANCHOR} 에서 구함 (kitting/calib_workbox.py, {time.strftime('%Y-%m-%d')}). "
                 f"touch {[t[0] for t in touches]} (구멍 중심), floor_z {floor_z}")
    print(f"저장: {settings.handeye_path} (이전 값: {backup})  t_c = {np.round(he.t_c, 1)}")


def shift() -> None:
    """카메라 위치(로봇 좌표, scan_workbox 자세 기준)를 dx, dy, dz [mm] 만큼 옮겨 handeye.json 의 t_c 를 고친다."""
    vals = {"dx": 0.0, "dy": 0.0, "dz": 0.0}
    for a in sys.argv[2:]:
        k, _, v = a.lstrip("-").partition("=")
        if k in vals:
            vals[k] = float(v)
    settings = VisionSettings.from_env()
    from taught_poses import TaughtPoses
    _, rpy = TaughtPoses(settings.pose_file).tcp(ANCHOR)
    he = HandEye.load(settings.handeye_path)
    old = json.loads(settings.handeye_path.read_text())
    backup = F.results_dir() / time.strftime("handeye_backup_%Y%m%d_%H%M%S.json")
    shutil.copy(settings.handeye_path, backup)
    delta = np.array([vals["dx"], vals["dy"], vals["dz"]])
    he.t_c = he.t_c + rpy_to_matrix(*rpy).T @ delta
    he.save(settings.handeye_path, note=old.get("note", "") + f" | shift {delta.tolist()} mm ({time.strftime('%Y-%m-%d %H:%M')})")
    print(f"카메라 위치를 {delta} mm 옮김. t_c = {np.round(he.t_c, 1)} (이전 값: {backup})")


def level() -> None:
    """바닥이 수평이 되게 회전을 고치고(카메라 중심 기준), 기준 재료로 x, y 를, 바닥점으로 z 를 다시 맞춘다."""
    argv = sys.argv
    npz = Path(argv[2])
    floors = [tuple(float(v) for v in argv[i + 1:i + 4]) for i, a in enumerate(argv) if a == "--floor"]
    if "--ref" not in argv or len(floors) < 2:
        raise SystemExit("--floor x y z 를 2개 이상, --ref <종류> x y 를 하나 준다.")
    i = argv.index("--ref")
    ref_fruit, ref_x, ref_y = argv[i + 1], float(argv[i + 2]), float(argv[i + 3])
    settings = VisionSettings.from_env()
    from taught_poses import TaughtPoses
    xyz, rpy = TaughtPoses(settings.pose_file).tcp(ANCHOR)
    z = np.load(npz)
    old = json.loads(settings.handeye_path.read_text())
    he = HandEye.load(settings.handeye_path, width=z["color"].shape[1])
    r_bt = rpy_to_matrix(*rpy)

    def evaluate(h: HandEye, label: str):
        items, dbg = F.detect(z["color"], z["depth"], h, xyz, rpy, F.load_refs())
        n_b = r_bt @ h.r_tc @ np.array(dbg["plane_n"])
        tilt = np.degrees(np.arccos(min(1.0, abs(n_b[2]) / np.linalg.norm(n_b))))
        # 바닥 평면(로봇 좌표)의 z 를 각 바닥점 x, y 에서 계산
        n_c, d_c = np.array(dbg["plane_n"]), dbg["plane_d"]
        foot = -d_c * n_c
        p0 = xyz + r_bt @ h.t_c + r_bt @ h.r_tc @ foot          # 바닥 위 한 점 (로봇 좌표)
        nb = n_b / n_b[2]
        zs = [p0[2] - nb[0] * (fx - p0[0]) - nb[1] * (fy - p0[1]) for fx, fy, _ in floors]
        ref = next((it for it in items if it.fruit == ref_fruit and it.hole_visible), None)
        msg = ", ".join(f"({fx:.0f},{fy:.0f}) 실제 {fz:.1f} 카메라 {zc:.1f}" for (fx, fy, fz), zc in zip(floors, zs))
        print(f"[{label}] 바닥 기울기 {tilt:.2f}°, 바닥 z: {msg}")
        if ref is not None:
            print(f"[{label}] {ref_fruit} 구멍 {ref.base_hole_xyz} (맞춘 위치 {ref_x}, {ref_y})")
        return n_b, zs, ref

    n_b, _, _ = evaluate(he, "고치기 전")
    # n_b 를 로봇 z 축으로 돌리는 최소 회전 (카메라 중심 기준)
    target = np.array([0.0, 0.0, 1.0])
    axis = np.cross(n_b, target)
    s_ = np.linalg.norm(axis)
    c_ = float(n_b @ target)
    if s_ > 1e-9:
        k = axis / s_
        kx = np.array([[0, -k[2], k[1]], [k[2], 0, -k[0]], [-k[1], k[0], 0]])
        rot = np.eye(3) + s_ * kx + (1 - c_) * kx @ kx
    else:
        rot = np.eye(3)
    he.r_tc = r_bt.T @ rot @ r_bt @ he.r_tc
    # x, y: 기준 재료 구멍이 맞춘 위치에 오게. z: 바닥점 평균 오차를 0 으로
    _, zs, ref = evaluate(he, "회전만 고친 뒤")
    if ref is None:
        raise SystemExit(f"{ref_fruit} 구멍을 찾지 못했습니다.")
    dz = float(np.mean([fz - zc for (_, _, fz), zc in zip(floors, zs)]))
    delta = np.array([ref_x - ref.base_hole_xyz[0], ref_y - ref.base_hole_xyz[1], dz])
    he.t_c = he.t_c + r_bt.T @ delta
    evaluate(he, "고친 뒤")
    if "--save" not in argv:
        print("저장하려면 --save 를 붙인다.")
        return
    backup = F.results_dir() / time.strftime("handeye_backup_%Y%m%d_%H%M%S.json")
    shutil.copy(settings.handeye_path, backup)
    he.k = old["intrinsics"]                     # 기본 내부값(848 폭)은 그대로 둔다
    he.save(settings.handeye_path, note=old.get("note", "") + f" | level: floor {floors}, ref {ref_fruit} ({ref_x}, {ref_y})"
            f" ({time.strftime('%Y-%m-%d %H:%M')})")
    print(f"저장: {settings.handeye_path} (이전 값: {backup})")


def main() -> None:
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "level":
        level()
    elif cmd == "shift":
        shift()
    elif cmd == "collect":
        collect()
    elif cmd == "fit":
        fit()
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
