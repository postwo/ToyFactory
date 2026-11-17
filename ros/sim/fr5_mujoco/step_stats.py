"""특정 스텝 시점의 이전(PPO_6) 대 이번 학습 지표 평균 출력. 사용법: python3 step_stats.py 300000 [이번 실행=PPO_8]"""
import glob, sys
import numpy as np
from tensorboard.backend.event_processing.event_accumulator import EventAccumulator
K = int(sys.argv[1]); cur = sys.argv[2] if len(sys.argv) > 2 else "PPO_8"
for r in ("PPO_6", cur):
    a = EventAccumulator(glob.glob(f"runs/{r}/events*")[0], size_guidance={"scalars": 0}); a.Reload()
    out = []
    for t in ["eval/success_rate", "eval/mean_ep_length", "rollout/success_rate", "rollout/ep_len_mean"]:
        v = np.array([(e.step, e.value) for e in a.Scalars(t)])
        lo = K - (50000 if "eval" in t else 25000)
        w = v[(v[:, 0] > lo) & (v[:, 0] <= K + 15000)]
        out.append(f"{w[:, 1].mean():.3f}")
    print(r, *out)
