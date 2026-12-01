"""스크립트 전문가 정책으로 시연 데이터를 모은다 (모방학습용).

사용법: python3 collect_demos.py [에피소드 수=400] [병렬 프로세스 수=env_rules.yaml] [--no-noise]  → demos.npz
- 기본은 카메라 인식 오차 노이즈(fr5_env.py 의 DEFAULT_PERC_NOISE)를 섞는다. 전문가는 오차가 섞인 값(관측)을 보고 움직이므로,
  정책이 "인식값이 약간 틀린 상황"에서의 동작을 배운다. --no-noise 면 정답 값만 쓴다.
- 일부 구간은 전문가 행동에 노이즈를 섞어 실행하되, 저장하는 정답 행동은 노이즈 없는 전문가 행동이다.
  (정책이 조금 어긋난 상태에서 되돌아오는 법도 배우게 하려는 것)
- 성공했고 키트박스·꼬챙이 등에 한 번도 닿지 않은 에피소드만 저장한다. 보상으로 구한 할인 누적 보상(returns)도 같이 저장해 가치함수 사전학습에 쓴다.
"""
import sys
from multiprocessing import Pool

import numpy as np

from env_rules import load_rules
from fr5_env import DEFAULT_PERC_NOISE, FR5SkewerEnv, expert_action

GAMMA = 0.99


def rollout(args):
    seed, noise, perc = args
    env = FR5SkewerEnv(perc_noise=perc)
    rng = np.random.default_rng(seed)
    obs, _ = env.reset(seed=seed)
    O, A, R = [], [], []
    info = {}
    for _ in range(env.max_steps):
        a = expert_action(env)
        run = a.copy()
        if noise > 0:
            run[:3] += rng.normal(0, noise, 3)       # 열고닫기(3번)는 노이즈 없이 그대로
            run[4] += rng.normal(0, noise)           # 그리퍼 회전에도 노이즈
        O.append(obs)
        A.append(a)
        obs, r, term, trunc, info = env.step(np.clip(run, -1, 1))
        R.append(r)
        if term or trunc:
            break
    ret, g = np.zeros(len(R), np.float32), 0.0
    for i in reversed(range(len(R))):
        g = R[i] + GAMMA * g
        ret[i] = g
    return info.get("is_success", False) and not info.get("touched", False), np.array(O, np.float32), np.array(A, np.float32), ret


if __name__ == "__main__":
    pos_args = [a for a in sys.argv[1:] if not a.startswith("--")]
    n = int(pos_args[0]) if pos_args else 400
    procs = int(pos_args[1]) if len(pos_args) > 1 else load_rules()["training"]["collect_procs"]
    perc = None if "--no-noise" in sys.argv else DEFAULT_PERC_NOISE
    print("인식 오차 노이즈:", perc or "없음")
    noises = [0.0, 0.15, 0.3]                          # 에피소드마다 번갈아 사용
    jobs = [(i, noises[i % 3], perc) for i in range(n)]
    with Pool(procs) as p:
        res = p.map(rollout, jobs, chunksize=4)
    ok = [r for r in res if r[0]]
    print(f"성공 {len(ok)}/{n} 에피소드, 샘플 {sum(len(r[1]) for r in ok)}개")
    for k, nz in enumerate(noises):
        sub = [r for i, r in enumerate(res) if i % 3 == k]
        print(f"  노이즈 {nz}: 성공률 {sum(r[0] for r in sub)}/{len(sub)}")
    np.savez_compressed("demos.npz", obs=np.concatenate([r[1] for r in ok]),
                        act=np.concatenate([r[2] for r in ok]), ret=np.concatenate([r[3] for r in ok]))
