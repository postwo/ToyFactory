"""전문가 시연(demos.npz)으로 PPO 정책을 모방학습(BC)으로 먼저 학습시키고, DAgger 로 보강한다.

사용법: python3 bc_pretrain.py [epochs=60] [dagger 라운드=5] [라운드당 에피소드=96] [병렬 프로세스=env_rules.yaml]
        → fr5_bc.zip (PPO 모델, train_ppo.py 가 이어서 미세조정)
- 정책(actor): 시연 행동과의 MSE 를 최소화
- 가치함수(critic): 롤아웃에서 구한 할인 누적 보상으로 회귀 (보상은 환경에서 이미 ×0.01 스케일)
- DAgger: 학습된 정책(+행동 노이즈)이 실제로 방문한 상태를 전문가가 다시 라벨링해 데이터에 합친 뒤 재학습.
  BC 정책이 정렬에서 조금 어긋난 상태(꿰기 직전)에서 되돌아오는 법을 배우게 해 확률적 성공률을 올린다.
- 라운드마다 결정론적 성공률과 노이즈를 섞은 성공률을 같이 출력한다.
"""
import sys
from multiprocessing import Pool

import numpy as np
import torch
from stable_baselines3 import PPO
from stable_baselines3.common.vec_env import DummyVecEnv

from env_rules import load_rules
from fr5_env import DEFAULT_PERC_NOISE, FR5SkewerEnv, expert_action

POLICY_KW = dict(net_arch=[256, 256])
INIT_LOG_STD = -3.0       # 미세조정 때 탐색 노이즈를 매우 작게 시작 (표준편차 약 0.05). 꿰기 허용오차가 4mm 라 노이즈가 크면 못 꿴다.
GAMMA = 0.99
TMP_MODEL = "dagger_tmp"


PERC = None if "--no-noise" in sys.argv else DEFAULT_PERC_NOISE


def _eval_chunk(args):
    path, seeds, noise = args
    torch.set_num_threads(1)
    model = PPO.load(path, device="cpu")
    env = FR5SkewerEnv(perc_noise=PERC)       # 평가도 학습과 같은 인식 오차 조건 (--no-noise 면 오차 없음)
    rng, wins = np.random.default_rng(seeds[0]), 0
    for s in seeds:
        obs, _ = env.reset(seed=s)
        for _ in range(env.max_steps):
            act, _ = model.predict(obs, deterministic=True)
            if noise > 0:
                act = np.clip(act + rng.normal(0, noise, act.shape), -1, 1)
            obs, _, term, trunc, info = env.step(act)
            if term or trunc:
                break
        wins += info["is_success"]
    return wins


def evaluate(pool, model, n=48, noise=0.0, seed0=10_000):
    model.save(TMP_MODEL)
    seeds = list(range(seed0, seed0 + n))
    k = 6
    jobs = [(TMP_MODEL, seeds[i::k], noise) for i in range(k)]
    return sum(pool.map(_eval_chunk, jobs)) / n


def dagger_rollout(args):
    """정책이 (노이즈 섞어서) 움직이고, 저장하는 정답 행동은 그 상태에서의 전문가 행동."""
    path, seed, beta, noise = args
    torch.set_num_threads(1)
    model = PPO.load(path, device="cpu")
    env = FR5SkewerEnv()
    rng = np.random.default_rng(seed)
    obs, _ = env.reset(seed=seed)
    O, A, R, info = [], [], [], {}
    for _ in range(env.max_steps):
        exp = expert_action(env)
        pol, _ = model.predict(obs, deterministic=True)
        run = (exp if rng.random() < beta else pol).astype(np.float64)   # 스텝마다 전문가/정책을 beta 확률로 섞음
        run[:3] += rng.normal(0, noise, 3)
        O.append(obs)
        A.append(exp)
        obs, r, term, trunc, info = env.step(np.clip(run, -1, 1))
        R.append(r)
        if term or trunc:
            break
    ret, g = np.zeros(len(R), np.float32), 0.0
    for i in reversed(range(len(R))):
        g = R[i] + GAMMA * g
        ret[i] = g
    return info.get("is_success", False), np.array(O, np.float32), np.array(A, np.float32), ret


def fit(pol, opt, obs, act, ret, epochs):
    n = len(obs)
    for ep in range(epochs):
        perm, tot_a, tot_v = torch.randperm(n), 0.0, 0.0
        for i in range(0, n, 512):
            idx = perm[i:i + 512]
            o = pol.obs_to_tensor(obs[idx].numpy())[0]
            mean = pol.get_distribution(o).distribution.mean
            loss_a = torch.nn.functional.mse_loss(mean, act[idx])
            loss_v = torch.nn.functional.mse_loss(pol.predict_values(o).squeeze(-1), ret[idx])
            opt.zero_grad()
            (loss_a + 0.5 * loss_v).backward()
            opt.step()
            tot_a += loss_a.item() * len(idx)
            tot_v += loss_v.item() * len(idx)
        if ep % 10 == 0 or ep == epochs - 1:
            print(f"  epoch {ep:3d}  행동 MSE {tot_a / n:.4f}  가치 MSE {tot_v / n:.4f}", flush=True)


def main():
    epochs = int(sys.argv[1]) if len(sys.argv) > 1 else 60
    rounds = int(sys.argv[2]) if len(sys.argv) > 2 else 5
    per_round = int(sys.argv[3]) if len(sys.argv) > 3 else 96
    procs = int(sys.argv[4]) if len(sys.argv) > 4 else load_rules()["training"]["bc_procs"]
    d = np.load("demos.npz")
    obs, act, ret = d["obs"], d["act"], d["ret"]
    print(f"시연 샘플 {len(obs)}개")
    model = PPO("MlpPolicy", DummyVecEnv([FR5SkewerEnv]), policy_kwargs=POLICY_KW, device="cpu")
    pol = model.policy
    opt = torch.optim.Adam(pol.parameters(), lr=1e-3)

    def tensors():
        return torch.tensor(obs), torch.tensor(act), torch.tensor(ret)

    print("[BC]")
    fit(pol, opt, *tensors(), epochs)
    for g in opt.param_groups:
        g["lr"] = 2e-4
    with Pool(procs) as pool:
        with torch.no_grad():
            pol.log_std.fill_(INIT_LOG_STD)
        b0, b1, b2 = (evaluate(pool, model, noise=nz) for nz in (0.0, 0.1, 0.2))
        print(f"BC 직후: 결정적 {b0:.0%} / 노이즈0.1 {b1:.0%} / 노이즈0.2 {b2:.0%}", flush=True)
        best = (b0 + b1 + b2, 0, {k: v.clone() for k, v in pol.state_dict().items()})
        for r in range(rounds):
            model.save(TMP_MODEL)
            beta = 0.3 if r == 0 else 0.0
            noises = [0.05, 0.1, 0.2]
            jobs = [(TMP_MODEL, 100_000 + r * 1000 + i, beta, noises[i % 3]) for i in range(per_round)]
            res = pool.map(dagger_rollout, jobs, chunksize=4)
            obs = np.concatenate([obs] + [x[1] for x in res])
            act = np.concatenate([act] + [x[2] for x in res])
            ret = np.concatenate([ret] + [x[3] for x in res])
            print(f"[DAgger {r + 1}/{rounds}] 롤아웃 성공 {sum(x[0] for x in res)}/{per_round}, 누적 샘플 {len(obs)}", flush=True)
            fit(pol, opt, *tensors(), max(epochs // 3, 10))
            with torch.no_grad():
                pol.log_std.fill_(INIT_LOG_STD)
            s0, s1, s2 = (evaluate(pool, model, noise=nz) for nz in (0.0, 0.1, 0.2))
            print(f"  → 결정적 {s0:.0%} / 노이즈0.1 {s1:.0%} / 노이즈0.2 {s2:.0%}", flush=True)
            if s0 + s1 + s2 >= best[0]:          # 라운드별 성능이 들쭉날쭉해서 마지막이 아니라 최고 라운드를 저장
                best = (s0 + s1 + s2, r + 1, {k: v.clone() for k, v in pol.state_dict().items()})
        pol.load_state_dict(best[2])
        print(f"최고 라운드: {best[1] if best[1] else 'BC'} (점수 {best[0]:.2f}/3)")
    model.save("fr5_bc")
    np.savez_compressed("demos_dagger.npz", obs=obs, act=act, ret=ret)
    print("저장: fr5_bc.zip, demos_dagger.npz")


if __name__ == "__main__":
    main()
