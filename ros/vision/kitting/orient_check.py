"""[실험] 관찰 자세에서 무늬 면 방향을 재고, 잡을 방향(rz)으로 돌린 관찰 자세에서 한 번 더 본 뒤 멈춘다 (hover 로 가지 않음).
2026-11-27: 방향이 90° 틀린 채 hover 까지 갔다가 올라와 다시 돌리는 일이 잦아, 사용자 제안으로 "돌린 자리에서 다시 확인" 단계를 넣었다.
  1) 기본 rz 관찰 자세 → flat_pose 로 각도 → 잡을 rz
  2) 잡을 rz 관찰 자세 (재료 중심으로 돌아감, 색으로 화면 가운데 다시 맞춤 ≤2번) → 사진 저장
     방향이 맞으면 카메라 정면에 민무늬 면, 양옆에 무늬 면이 보인다. 앞 테두리 각도로 몇 도 비뚤어졌는지도 알려 준다.
  3) 여기서 멈춘다. 사람이 확인하면 관찰 높이에서 바로 hover 로 (nudge_tool to) → 다시 물어본 뒤 grasp.
  1)→2), 다시 맞추기, 2)→hover 는 위로 올라가지 않고 직선으로 옮기고 돌린다 (2026-11-27 사용자 요청).
  틀렸으면 --rz=<rz±90> 로 1) 없이 2) 만 다시 한다.
실행 (ros/vision, manipulator/.env 를 불러오고 ROS_DOMAIN_ID=87, PYTHONNOUSERSITE=1, FR5_POSE_FILE 빼고):
  python3 kitting/orient_check.py orange 571.6 -54.3 --confirm-motion
  python3 kitting/orient_check.py orange 571.6 -54.3 --rz=-20.5 --confirm-motion
FR5 실행 로그가 켜져 있으면 방향 판정을 vision.jsonl(kind orient)에, 팔 이동은 단계 orient 로 events.jsonl 에 남긴다.
끝날 때 결과 한 줄(run_result)을 찍는다: {"ok": true, "rz": 잡을 rz, "edge_off": 앞 테두리 차이 deg 또는 null, "photo": 확인 사진}
  멈추면 {"ok": false, "code": "<원인 코드>", "reason": "..."} (닿지 않으면 UNREACHABLE, 비상정지면 MOTION_STOPPED)."""
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import numpy as np  # noqa: E402

import flat_pose as FP  # noqa: E402
import pick_item as P  # noqa: E402
import run_result as RR  # noqa: E402
import runlog  # noqa: E402
from handeye import HandEye  # noqa: E402
from settings import VisionSettings  # noqa: E402

BASE_RZ = -109.29


def move_low(tx: float, ty: float, tz: float, yaw: float, what: str) -> None:
    """관찰 높이에서 바로 옮기고 돌린다 (직선 이동, 위로 올라갔다 내려오지 않음).
    2026-11-27 사용자: 관찰 높이(TCP z 40 = 재료 윗면보다 약 77 mm 위)에서 돌려도 걸리는 것이 없다.
    닿는지는 nudge_tool 이 움직이기 전에 보고, 닿지 않으면 움직이지 않고 UNREACHABLE 로 멈춘다 (미리 확인하지 않음: 확인마다 FR5 접속 약 4 초)"""
    P.run_tool(["nudge_tool", "to", f"--ax={tx:.1f}", f"--ay={ty:.1f}", f"--az={tz:.1f}", f"--arx={P.VERTICAL_RX}",
                "--ary=0", f"--arz={yaw:.2f}", f"--min-z={P.B.FLOOR_Z + 2:.0f}", "--max-travel=200"], what, True, "orient")


def clamp_to_tray(look: np.ndarray) -> np.ndarray:
    """2026-12-02: 작업박스 앞쪽 재료는 관찰 자세가 작업 범위(FR5_TRAY_X/Y_MIN/MAX)를 벗어나 tray_pick_tool 이 거부한다
    → 범위 안으로 맞춘다 (재료는 화면에 조금 아래로 보인다)."""
    def rng(name, default):
        try:
            return float(os.environ.get(name, ""))
        except ValueError:
            return default
    lo = np.array([rng("FR5_TRAY_X_MIN", -1e9), rng("FR5_TRAY_Y_MIN", -1e9)]) + 1.0
    hi = np.array([rng("FR5_TRAY_X_MAX", 1e9), rng("FR5_TRAY_Y_MAX", 1e9)]) - 1.0
    clamped = np.clip(look, lo, hi)
    if np.linalg.norm(clamped - look) > 0.05:
        print(f"  관찰 자세 ({look[0]:.1f}, {look[1]:.1f}) 가 작업 범위 밖이라 ({clamped[0]:.1f}, {clamped[1]:.1f}) 로 맞춥니다")
    return clamped


def run(name: str, x: float, y: float, rz_arg: float | None) -> dict:
    import two_view_collect as T
    base = BASE_RZ
    s = VisionSettings.from_env(); he = HandEye.load(s.handeye_path, width=1920)
    out = P.F.results_dir() / time.strftime("orient_check_%Y%m%d"); out.mkdir(parents=True, exist_ok=True)
    if rz_arg is None:
        look = clamp_to_tray(np.array([x, y]) - P.look_offset(he, base))
        P.run_tool(["tray_pick_tool", "approach", f"--x={look[0]:.1f}", f"--y={look[1]:.1f}", f"--yaw={base}",
                    f"--hover-clear={P.LOOK_Z - P.B.FLOOR_Z:.1f}"], "관찰 자세", True, "orient")
        t0 = time.monotonic()
        P.capture(name, out, settle_s=0.8)
        r = FP.analyze(str(out / f"{name}.npz"), name)
        if r is None or "normal" not in r:
            runlog.vision("orient", "not_measured", latency_s=time.monotonic() - t0, cause_code="ORIENT_NOT_MEASURED",
                          detail={"stage": "measure", "segs": r and r.get("segs"), "photo": str(out / f"{name}.npz"), "fallback": "base_rz"})
            # 2026-12-02: 파인애플처럼 자동으로 무늬 면 방향을 못 재는 재료는 멈추지 않고 기본 방향에서 시작한다. 뒤의 정면 판단(face_check)이
            # 이 방향과 90° 돌린 방향을 비교해 맞는 쪽을 고르고, 앞 테두리 각도로 고친다.
            print("방향을 못 쟀습니다:", r and r.get("segs"), f"→ 기본 방향 rz {base} 에서 확인을 시작합니다")
            rz = base
        else:
            ang = r["normal"]
            cands = [ang - 180.0, ang, ang - 360.0]
            rz = min(cands, key=lambda a: abs(a - base))
            runlog.vision("orient", "measured", score=r.get("plain_pattern"), latency_s=time.monotonic() - t0,
                          detail={"stage": "measure", "normal_deg": round(ang, 1), "grip_rz": round(rz, 2), "base_rz": base,
                                  "photo": str(out / f"{name}.npz")})
            print(f"[1] 무늬 면 방향 {ang:.1f}° (무늬 점수 {r['plain_pattern']:.2f}) → 잡을 rz {rz:.1f} (기본 {base} 대비 {rz - base:+.1f}°)")
    else:
        rz = rz_arg
        print(f"[1] 건너뜀: 잡을 rz {rz:.1f} (--rz)")

    # 2. 잡을 rz 로 돌린 관찰 자세. 손-눈이 돌린 자세에서 어긋나므로(2026-11-27 최대 30 mm) 색으로 다시 맞춘다.
    refs = P.F.load_refs()
    zt = P.B.FLOOR_Z + P.FRUITS[name]["height"] / 2
    look = np.array([x, y]) - P.look_offset(he, rz)
    first = look.copy(); track = np.array([x, y])
    tag = f"{name}_check_{time.strftime('%H%M%S')}"

    def go_look() -> None:
        if P.read_tcp()[0][2] < P.LOOK_Z + 30:      # 이미 관찰 높이 → 그 높이에서 바로 옮기고 돌린다
            move_low(look[0], look[1], P.LOOK_Z, rz, "확인 자세 (관찰 높이에서 바로)")
        else:                                        # scan 자세 등 높은 곳에서 시작 (--rz)
            P.run_tool(["tray_pick_tool", "approach", f"--x={look[0]:.1f}", f"--y={look[1]:.1f}", f"--yaw={rz:.2f}",
                        f"--hover-clear={P.LOOK_Z - P.B.FLOOR_Z:.1f}"], "확인 자세", True, "orient")

    flipped = False
    seen = None
    for k in range(3):
        print(f"[2.{k}] 확인 자세: TCP ({look[0]:.1f}, {look[1]:.1f}, z {P.LOOK_Z:.0f}) rz {rz:.1f}")
        try:
            go_look()
        except P.Stop as e:
            # 2026-12-02: 손가락 닫힘 방향은 180° 주기라 rz 와 rz±180 은 같은 잡기다. 고른 각도가 팔이 닿지 않으면 (움직이지 않았을 때만) 반대 각도로 한 번 더.
            if k == 0 and not flipped and e.code == "UNREACHABLE":
                flipped = True
                rz = (rz + 180.0 + 180.0) % 360.0 - 180.0
                look = np.array([x, y]) - P.look_offset(he, rz); first = look.copy()
                print(f"  [닿지 않음] 같은 잡기인 반대 각도 rz {rz:.1f} 로 다시 시도")
                runlog.vision("orient", "flipped_180", detail={"stage": "reach", "grip_rz": round(rz, 2)})
                print(f"[2.{k}] 확인 자세: TCP ({look[0]:.1f}, {look[1]:.1f}, z {P.LOOK_Z:.0f}) rz {rz:.1f}")
                go_look()
            else:
                raise
        color, depth, lxyz, lrpy = P.capture(tag, out, settle_s=1.5)
        seen, cam = T.locate(color, he, lxyz, lrpy, name, track, refs)
        if seen is None:
            print("  재료를 화면에서 못 찾음 → 이 자리에서 멈춤"); break
        track = cam.point_at_z(*seen["uv"], zt)[:2]
        d = track - cam.point_at_z(*P.LOOK_PX, zt)[:2]
        print(f"  보임 uv {seen['uv']}, 화면 목표 {P.LOOK_PX} 까지 {np.linalg.norm(d):.1f} mm")
        if np.linalg.norm(d) < 8.0 or k == 2:
            break
        if np.linalg.norm(look + d - first) > T.MAX_DRIFT_MM:
            print(f"  첫 자리에서 {T.MAX_DRIFT_MM:.0f} mm 넘게 벗어남 → 따라가지 않음"); break
        look = look + d

    # 앞 테두리 각도: 방향이 맞든 90° 틀리든 앞 테두리는 손가락 닫힘 방향(rz+180)과 나란해야 한다 → 비뚤어진 각도만 알려 준다.
    # 맞는지(정면이 민무늬인지)는 face_check 가 본다 (run_kitting.pick_flat).
    photo = out / f"{tag}.npz"
    r2 = FP.analyze(str(photo), name)
    grip = (rz + 180.0) % 180.0
    check = {"stage": "check", "grip_rz": round(rz, 2), "look_tcp": look.round(1).tolist(), "photo": str(photo),
             "seen": seen is not None}
    off = None
    if r2 and r2.get("segs"):
        e = r2["segs"][0]["ang"]
        off = (e - grip + 90.0) % 180.0 - 90.0
        print(f"[3] 앞 테두리 {e:.1f}°, 손가락 닫힘 방향 {grip:.1f}° → 차이 {off:+.1f}°"
              + ("" if abs(off) <= 5 else f"  (5° 넘음: rz {rz + off:.1f} 로 고치는 것을 검토)"))
        check.update(edge_deg=round(e, 1), grip_axis_deg=round(grip, 1), edge_off_deg=round(off, 1))
        runlog.vision("orient", "checked", score=abs(round(off, 1)),
                      cause_code=None if abs(off) <= 5 else "ORIENT_EDGE_OFF", detail=check)
    else:
        print("[3] 앞 테두리를 못 찾음")
        runlog.vision("orient", "edge_not_found", cause_code="ORIENT_EDGE_NOT_FOUND", detail=check)
    print(f"확인 자세에서 멈춤. 사진: {photo}")
    print(f"  정면이 민무늬 면(무늬 면은 양옆)이면 → hover (관찰 높이에서 바로): nudge_tool to --ax={x} --ay={y} --az={P.B.FLOOR_Z + P.HOVER_CLEAR:.0f} --arz={rz:.2f}")
    print(f"  정면이 무늬 면이면 → 90° 돌려 다시: --rz={rz + 90 if rz + 90 <= 180 else rz - 270:.1f} 또는 --rz={rz - 90:.1f}")
    return {"ok": True, "rz": round(float(rz), 2), "edge_off": None if off is None else round(float(off), 1),
            "photo": str(photo), "seen": seen is not None}


def main(argv: list[str]) -> int:
    if "--confirm-motion" not in argv:
        print("로봇이 움직입니다. 주변을 확인하고 --confirm-motion 을 붙여 실행하세요.", file=sys.stderr)
        return 2
    name, x, y = argv[0], float(argv[1]), float(argv[2])
    rz_arg = next((float(a.split("=", 1)[1]) for a in argv if a.startswith("--rz=")), None)
    runlog.set_item(name)
    result: dict = {"ok": False, "code": "UNEXPECTED_EXIT", "reason": "orient_check 이 결과 없이 끝났습니다"}
    try:
        result = run(name, x, y, rz_arg)
        return 0
    except BaseException as e:  # noqa: BLE001  멈춘 원인 코드를 부른 쪽에 넘긴다
        result = RR.failure(e)
        if isinstance(e, KeyboardInterrupt):
            raise
        # 실행 로그: 도구 실패는 arm.run_tool 이, 전체 멈춤은 run_kitting 이 남긴다 (여기서 또 남기면 겹친다)
        print(f"[멈춤] {result['reason']}")
        return 1
    finally:
        RR.emit(result)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
