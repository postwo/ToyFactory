"""runs/<run> 의 학습 스텝이 목표 스텝 이상이 될 때까지 기다렸다가 끝난다 (백그라운드 알림용). 사용법: python3 wait_step.py PPO_8 100000"""
import glob, sys, time
from tensorboard.backend.event_processing.event_accumulator import EventAccumulator
run, target = sys.argv[1], int(sys.argv[2])
while True:
    f = sorted(glob.glob(f"runs/{run}/events*"))
    if f:
        a = EventAccumulator(f[-1], size_guidance={"scalars": 0}); a.Reload()
        pts = a.Scalars("rollout/success_rate") if "rollout/success_rate" in a.Tags()["scalars"] else []
        if pts and pts[-1].step >= target:
            print("도달", pts[-1].step, flush=True); break
    time.sleep(20)
