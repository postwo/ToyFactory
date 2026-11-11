"""학습 로그(tensorboard runs/)와 모델을 분석해 '왜 성공률이 안 오르는지' 자동 진단한다.

사용법
  python3 analyze_runs.py                  # runs/ 의 모든 run 요약 + 자동 진단
  python3 analyze_runs.py runs/PPO_5       # 특정 run 만
  python3 analyze_runs.py --eval [모델]    # 모델을 결정론적/노이즈 정책으로 직접 평가하고 실패 원인·목표별 실패 집계
                                           #   (모델 기본값 checkpoints_rand/best_model, 없으면 checkpoints_rand/latest)

진단 규칙 (임계값은 이번 학습에서 겪은 문제 기준)
  - explained_variance ≈ 0, value_loss 큼  → 크리틱 실패 (보상 스케일/형태 문제)
  - rollout/success_rate 가 초반 대비 하락 → 정책 붕괴/열화 (노이즈·학습률·크리틱 문제)
  - eval/success_rate ≫ rollout/success_rate → 정책은 좋은데 탐색 노이즈가 정밀도를 깎는 중 (log_std 낮추기)
  - ep_len_mean ≈ max_steps 인데 성공률 0  → 부분 보상만 챙기고 마무리 안 함 (보상 해킹)
  - 로그가 끝난 시각 → 비정상 종료 여부 판단 참고
"""
import collections
import glob
import os
import sys
import time

import numpy as np

SCALARS = ["rollout/success_rate", "eval/success_rate", "rollout/ep_len_mean", "rollout/ep_rew_mean",
           "train/explained_variance", "train/value_loss", "train/approx_kl", "train/std", "train/entropy_loss"]


def load_run(path):
    from tensorboard.backend.event_processing.event_accumulator import EventAccumulator
    ea = EventAccumulator(path, size_guidance={"scalars": 0})
    ea.Reload()
    out = {}
    for t in SCALARS:
        if t in ea.Tags()["scalars"]:
            ev = ea.Scalars(t)
            out[t] = (np.array([e.step for e in ev]), np.array([e.value for e in ev]))
    files = glob.glob(os.path.join(path, "events.out.tfevents.*"))
    out["_mtime"] = max((os.path.getmtime(f) for f in files), default=0)
    return out


def seg(v, k=5):
    """값 배열을 k 구간 평균으로 줄여서 추세만 보여줌."""
    return [float(np.mean(c)) for c in np.array_split(v, min(k, len(v)))]


def diagnose(r, max_steps=300):
    msgs = []
    g = lambda k: r[k][1] if k in r else None
    sr, ev, vl, el = g("rollout/success_rate"), g("train/explained_variance"), g("train/value_loss"), g("rollout/ep_len_mean")
    es = g("eval/success_rate")
    if ev is not None and len(ev) >= 5 and np.mean(ev[-5:]) < 0.1:
        msgs.append("크리틱 실패: explained_variance≈0 → 어드밴티지가 노이즈. 보상 스케일(REWARD_SCALE)·성공 보너스 형태·BC 가치 사전학습 점검")
    if vl is not None and len(vl) >= 5 and np.mean(vl[-5:]) > 100:
        msgs.append(f"value_loss 과대({np.mean(vl[-5:]):.0f}): 보상 크기가 너무 큼 → 스케일 낮추기")
    if sr is not None and len(sr) >= 10:
        a, b = np.mean(sr[:5]), np.mean(sr[-5:])
        if b < a - 0.05:
            msgs.append(f"정책 열화: 성공률 {a:.0%} → {b:.0%}. 학습률↓, log_std↓, target_kl 사용, 크리틱 정상 여부 확인")
        if b < 0.05 and a > 0.5:
            msgs.append("정책 붕괴: 초반엔 성공했다가 0% 로 떨어짐 (BC→PPO 전환 시 크리틱/노이즈 문제의 전형)")
    if sr is not None and el is not None and len(el) and np.mean(el[-5:]) > 0.95 * max_steps and np.mean(sr[-5:]) < 0.05:
        msgs.append("보상 해킹 의심: 에피소드가 시간초과로 끝나고 성공 0% → 부분 보상만 반복 획득. 보상 형태/성공 보너스 점검")
    if es is not None and sr is not None and len(es) and len(sr):
        gap = es[-1] - np.mean(sr[-3:])
        if gap > 0.05:
            msgs.append(f"결정론적 평가({es[-1]:.0%}) ≫ 학습 중 성공률({np.mean(sr[-3:]):.0%}): 정책은 충분, 탐색 노이즈가 정밀도를 깎는 중 → log_std 더 낮추기")
    if sr is None:
        msgs.append("success_rate 기록 없음 (너무 일찍 끝났거나 구버전 run)")
    return msgs or ["뚜렷한 이상 징후 없음"]


def report_run(path):
    r = load_run(path)
    if not any(k in r for k in SCALARS):
        return
    last = max((s[-1] for k, (s, v) in ((k, r[k]) for k in SCALARS if k in r)), default=0)
    age = (time.time() - r["_mtime"]) / 60
    print(f"\n=== {path}  (최대 {last:,} 스텝, 마지막 기록 {time.strftime('%m-%d %H:%M', time.localtime(r['_mtime']))} / {age:.0f}분 전)")
    for k in SCALARS:
        if k in r:
            fmt = "{:.3f}" if "loss" not in k and "rew" not in k else "{:.1f}"
            print(f"  {k:26s} " + " → ".join(fmt.format(x) for x in seg(r[k][1])))
    for m in diagnose(r):
        print("  ▶", m)


def eval_model(model_path):
    from stable_baselines3 import PPO
    from fr5_env import FR5SkewerEnv
    m = PPO.load(model_path, device="cpu")
    env = FR5SkewerEnv()
    N = 60
    for label, noise in (("결정론적", 0.0), ("노이즈0.1", 0.1), ("노이즈0.2", 0.2)):
        rng = np.random.default_rng(0)
        why, tot, fail = collections.Counter(), collections.Counter(), collections.Counter()
        ok = 0
        for ep in range(N):
            o, i = env.reset(seed=1000 + ep)
            grasped = False
            for _ in range(env.max_steps):
                a, _ = m.predict(o, deterministic=True)
                if noise:
                    a = np.clip(a + rng.normal(0, noise, a.shape), -1, 1)
                o, _, te, tr, i = env.step(a)
                grasped |= i["grasped"]
                if te or tr:
                    break
            tot[i["target"]] += 1
            ok += i["is_success"]
            if not i["is_success"]:
                fail[i["target"]] += 1
                why["낙하/이탈" if i["dropped"] else ("집었지만 꿰기 실패(시간초과)" if grasped else "집기 실패(시간초과)")] += 1
        print(f"[{label:8s}] 성공 {ok}/{N} ({ok / N:.0%})  실패원인 {dict(why)}")
        if fail:
            print("   목표별 실패:", {k: f"{v}/{tot[k]}" for k, v in fail.items()})


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if "--eval" in sys.argv:
        default = "checkpoints_rand/best_model" if os.path.exists("checkpoints_rand/best_model.zip") else "checkpoints_rand/latest"
        eval_model(args[0] if args else default)
    else:
        runs = args or sorted(glob.glob("runs/PPO_*"), key=lambda p: int(p.rsplit("_", 1)[1]))
        for p in runs:
            report_run(p)
