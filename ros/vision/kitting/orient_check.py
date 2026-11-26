"""[실험] 관찰 자세에서 무늬 면 방향을 재고, 그 방향으로 그리퍼를 돌려 재료 위 hover 까지만 간다 (내려가지 않음).
사람이 손가락 방향을 확인한 뒤 tray_pick_tool grasp 로 잡는다. 90° 틀릴 수 있다 (flat_pose 참고).
실행 (ros/vision, manipulator/.env 를 불러오고 ROS_DOMAIN_ID=87): python3 kitting/orient_check.py lemon 578.0 87.9 --confirm-motion"""
import sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import time
import numpy as np
import pick_item as P
import flat_pose as FP
from handeye import HandEye
from settings import VisionSettings
from pathlib import Path
if "--confirm-motion" not in sys.argv:
    sys.exit("로봇이 움직입니다. 주변을 확인하고 --confirm-motion 을 붙여 실행하세요.")
name, x, y = sys.argv[1], float(sys.argv[2]), float(sys.argv[3])
base = -109.29
s = VisionSettings.from_env(); he = HandEye.load(s.handeye_path, width=1920)
out = P.F.results_dir() / time.strftime("orient_check_%Y%m%d"); out.mkdir(parents=True, exist_ok=True)
look = np.array([x, y]) - P.look_offset(he, base)
P.run_tool(["tray_pick_tool", "approach", f"--x={look[0]:.1f}", f"--y={look[1]:.1f}", f"--yaw={base}",
            f"--hover-clear={P.LOOK_Z - P.B.FLOOR_Z:.1f}"], "관찰 자세", True)
P.capture(name, out, settle_s=0.8)
r = FP.analyze(str(out / f"{name}.npz"), name)
if r is None or "normal" not in r:
    print("방향을 못 쟀습니다:", r and r.get("segs")); sys.exit(1)
ang = r["normal"]
cands = [ang - 180.0, ang, ang - 360.0]
rz = min(cands, key=lambda a: abs(a - base))
print(f"무늬 면 방향 {ang:.1f}° (무늬 점수 {r['plain_pattern']:.2f}) → 그리퍼 rz {rz:.1f} (기본 {base} 대비 {rz - base:+.1f}°)")
P.run_tool(["tray_pick_tool", "approach", f"--x={x}", f"--y={y}", f"--yaw={rz:.2f}"], "hover", True)
print(f"hover: x {x} y {y} rz {rz:.2f}")
