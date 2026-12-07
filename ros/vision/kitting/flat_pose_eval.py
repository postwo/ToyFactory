"""[실험] flat_pose 를 2026-11-26 정답 있는 사진으로 평가한다 (ros/vision 에서 실행, 사진은 results/kitting/ 에만 있음).
정답: 그날 실제로 잡은 위치·방향 (사람이 hover 에서 확인). closeup·lookset 은 무늬 면 법선 70.7° (rz -109.29 + 180)."""
import sys, json, numpy as np
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import flat_pose as FP
R = "results/kitting/"
morning = {"pineapple": (723.7, -34.2), "dragonfruit": (668.3, -79.8), "lemon": (587.9, 103.0),
           "kiwi": (650.6, 101.0), "starfruit": (727.2, 35.0), "orange": (585.0, -59.1)}
cases = []
for n, c in morning.items():
    cases.append((R + f"closeup_20261126/{n}.npz", n, 70.7, c))
for n, c in {**morning, "pineapple": (729.8, -48.9)}.items():
    for dd in ("-15", "+0", "+15"):
        cases.append((R + f"lookset_20261126/{n}_{dd}.npz", n, 70.7 if n != "pineapple" else 67.2, c))
cases += [(R + "orient_check_20261126/pineapple.npz", "pineapple", 67.2, (729.8, -48.9)),
          (R + "orient_check_20261126/starfruit.npz", "starfruit", 63.6, (727.2, 35.0)),
          (R + "orient_check_20261126/lemon.npz", "lemon", 119.6, (574.0, 94.9)),
          (R + "orient_check_20261126/kiwi.npz", "kiwi", 2.0, (651.8, 93.0))]
for npz, n, ta, tc in cases:
    r = FP.analyze(npz, n)
    tag = npz.split("/")[-2][:7] + "/" + npz.split("/")[-1][:-4]
    if r is None or "normal" not in r:
        print(f"{tag:28s} 실패 {r and [(round(s['ang'],1), s['pattern']) for s in r['segs']]}"); continue
    da = (r["normal"] - ta + 90) % 180 - 90
    nv = np.array(r["nv"]); dc = r["c_normal"] - np.array(tc) @ nv
    segs = " ".join(f"[{s['ang']:.0f}° {s['len']:.0f}mm pat {s['pattern'] if s['pattern'] is None else round(s['pattern'],2)}]" for s in r["segs"])
    print(f"{tag:28s} 각도 오차 {da:+5.1f}°  중심(닫힘 방향) 오차 {dc:+5.1f} mm  폭 {r['extent']:4.1f}  {segs}")
