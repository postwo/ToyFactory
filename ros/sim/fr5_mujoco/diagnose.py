"""정책이 어디서, 어떤 과일에서 실패하는지 진단한다. (학습을 멈출 필요 없음)

  python3 diagnose.py                          # checkpoints/latest.zip, 과일당 20회
  python3 diagnose.py fr5_bc.zip 30            # 모델 파일, 과일당 횟수
  python3 diagnose.py expert 30                # 규칙 기반 전문가 (BC 상한선 확인용)
  python3 diagnose.py checkpoints/latest.zip 20 --stochastic   # 학습 때처럼 확률적 행동

주의: 학습 중인 파일을 직접 읽는 대신 먼저 복사해서 쓰는 것을 권장.
  cp checkpoints/latest.zip /tmp/snap.zip && python3 diagnose.py /tmp/snap.zip

실패 분류 (에피소드마다 한 가지):
  1 집기 실패        한 번도 양쪽 손가락으로 잡지 못함
  2 낙하(집기 중)    잡기 전에 모형이 떨어지거나 밀려남
  3 낙하(운반 중)    잡은 뒤 떨어뜨림
  4 들어올리기 실패  잡았지만 5cm 이상 못 올림
  5 정렬 실패        올렸지만 꼬챙이 2cm 안으로 못 들어감
  6 꿰기 실패        꼬챙이 위까지 갔지만 구멍에 끼워 내리지 못함
"""
import sys
from collections import Counter, defaultdict
from multiprocessing import Pool

import numpy as np

from fr5_env import FR5SkewerEnv, expert_action

CAUSES = ["성공", "집기 실패", "낙하(집기 중)", "낙하(운반 중)", "들어올리기 실패", "정렬 실패", "꿰기 실패"]


def run_episode(args):
    path, target, seed, deterministic = args
    env = FR5SkewerEnv()
    model = None
    if path != "expert":
        from stable_baselines3 import PPO
        model = PPO.load(path, device="cpu")
    obs, _ = env.reset(seed=seed, options={"target": target})
    z0 = env.site()[2]
    ever_grasp, max_lift, min_dxy_lifted, min_dxy = False, 0.0, 9.0, 9.0
    info = {}
    while True:
        act = expert_action(env) if model is None else model.predict(obs, deterministic=deterministic)[0]
        obs, _, term, trunc, info = env.step(act)
        s = env.site()
        dxy = float(np.linalg.norm(s[:2] - env.axis_xy(s[2])))
        min_dxy = min(min_dxy, dxy)
        ever_grasp |= info["grasped"]
        lift = s[2] - z0
        max_lift = max(max_lift, lift)
        if ever_grasp and lift > 0.05:
            min_dxy_lifted = min(min_dxy_lifted, dxy)
        if term or trunc:
            break
    if info["is_success"]:
        cause = 0
    elif info["dropped"]:
        cause = 3 if ever_grasp else 2
    elif not ever_grasp:
        cause = 1
    elif max_lift < 0.05:
        cause = 4
    elif min_dxy_lifted > 0.02:
        cause = 5
    else:
        cause = 6
    return target, cause, env.t, min_dxy_lifted


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    path = args[0] if args else "checkpoints/latest.zip"
    per = int(args[1]) if len(args) > 1 else 20
    det = "--stochastic" not in sys.argv
    pieces = FR5SkewerEnv().pieces
    jobs = [(path, p, 1000 + i, det) for p in pieces for i in range(per)]
    print(f"모델: {path}  과일 {len(pieces)}종 × {per}회 = {len(jobs)}회  ({'결정적' if det else '확률적'} 행동)")
    with Pool(8) as pool:
        res = pool.map(run_episode, jobs, chunksize=4)

    by = defaultdict(Counter)
    for tgt, cause, _, _ in res:
        by[tgt][cause] += 1
    total = Counter(c for _, c, _, _ in res)

    print(f"\n전체 성공률: {total[0]}/{len(res)} = {100 * total[0] / len(res):.1f}%\n")
    print("과일별 성공률")
    for p in pieces:
        n = sum(by[p].values())
        print(f"  {p:16s} {by[p][0]:3d}/{n}  {'#' * int(20 * by[p][0] / n)}")

    fails = len(res) - total[0]
    print(f"\n실패 원인 (실패 {fails}회)")
    for c in range(1, len(CAUSES)):
        if total[c]:
            who = ", ".join(f"{p}:{by[p][c]}" for p in pieces if by[p][c])
            print(f"  {CAUSES[c]:14s} {total[c]:3d}회 ({100 * total[c] / fails:.0f}%)  [{who}]")
    ok_steps = [t for _, c, t, _ in res if c == 0]
    if ok_steps:
        print(f"\n성공 에피소드 평균 길이: {np.mean(ok_steps):.0f} 스텝")
