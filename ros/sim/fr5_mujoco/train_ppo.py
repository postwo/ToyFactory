"""FR5 꼬치 꿰기 PPO 학습. 로봇 여러 대 = 환경 여러 개를 프로세스로 병렬 실행.

순서
  python3 collect_demos.py     # 1) 전문가 시연 수집 → demos.npz
  python3 bc_pretrain.py       # 2) 모방학습 + DAgger → fr5_bc.zip
  python3 train_ppo.py         # 3) BC 모델에서 이어서 PPO 미세조정 → fr5_skewer_ppo.zip

사용법: python3 train_ppo.py [스텝=1000000] [병렬 환경 수=8] [--scratch] [--resume] [--no-noise]
  --scratch : BC 없이 처음부터 학습 (비교용, 꿰기 단계에서 막힐 가능성이 큼)
  --resume  : checkpoints_rand/latest.zip 에서 이어서 학습 (PC 가 꺼졌을 때)
  --no-noise: 카메라 인식 오차 노이즈 없이 학습 (기본은 노이즈를 섞는다. fr5_env.py 의 DEFAULT_PERC_NOISE:
              목표 과일의 인식 위치 0~5mm·방향 ±20도 오차, 에피소드의 30%는 집은 뒤에도 위치 오차가 남음.
              정책 관측과 전문가만 어긋난 값을 보고, 보상과 성공 판정은 정답 기준)
환경: 매 에피소드 모형 10개가 영역 안에 무작위로 놓인다 (fr5_env.py 의 layout="random").
확인: tensorboard --logdir runs
  rollout/success_rate = 탐색 노이즈를 섞은 학습 중 성공률,  eval/success_rate = 결정론적 정책의 진짜 성공률
  최고 성공률 모델은 checkpoints_rand/best_model.zip 에 저장된다.
"""
import os
import sys

from stable_baselines3 import PPO
from stable_baselines3.common.callbacks import BaseCallback, EvalCallback
from stable_baselines3.common.env_util import make_vec_env
from stable_baselines3.common.vec_env import SubprocVecEnv

from fr5_env import DEFAULT_PERC_NOISE, FR5SkewerEnv

CKPT = "checkpoints_rand"   # 모형 위치를 무작위로 바꾸는 학습의 저장 폴더 (고정 배치 모델은 archive_fixedpos/ 에 따로 보관)
LOG_STD_INIT = -3.0     # 탐색 표준편차 약 0.05 (꿰기 허용오차 4mm 에 비해 노이즈가 크면 실패)
LR_FINETUNE = 3e-5


class SuccessLog(BaseCallback):
    """종료된 에피소드 중 성공 비율을 tensorboard 에 기록."""

    def __init__(self):
        super().__init__()
        self.wins, self.done = 0, 0

    def _on_step(self):
        for info, d in zip(self.locals["infos"], self.locals["dones"]):
            if d:
                self.done += 1
                self.wins += bool(info.get("is_success"))
        return True

    def _on_rollout_end(self):
        if self.done:
            self.logger.record("rollout/success_rate", self.wins / self.done)
            self.wins = self.done = 0


class SaveLatest(BaseCallback):
    """매 롤아웃마다 최신 모델을 checkpoints_rand/latest.zip 에 저장 (watch_live.py 가 읽어서 보여줌)."""

    def _on_step(self):
        return True

    def _on_rollout_end(self):
        os.makedirs(CKPT, exist_ok=True)
        self.model.save(f"{CKPT}/tmp")
        os.replace(f"{CKPT}/tmp.zip", f"{CKPT}/latest.zip")   # 읽는 도중 깨지지 않게 통째로 교체


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    steps = int(args[0]) if args else 1_000_000
    n_envs = int(args[1]) if len(args) > 1 else 8       # 10개는 메모리(15GB, swap 없음)·CPU 부담이 커서 8개로
    kw = dict(env_kwargs=dict(perc_noise=None if "--no-noise" in sys.argv else DEFAULT_PERC_NOISE))
    print("인식 오차 노이즈:", kw["env_kwargs"]["perc_noise"] or "없음")
    env = make_vec_env(FR5SkewerEnv, n_envs=n_envs, vec_env_cls=SubprocVecEnv, **kw)
    eval_env = make_vec_env(FR5SkewerEnv, n_envs=1, **kw)     # 결정론적 평가 전용 (같은 노이즈 조건)
    common = dict(n_steps=512, batch_size=1024, tensorboard_log="runs", verbose=1)
    if "--resume" in sys.argv and os.path.exists(f"{CKPT}/latest.zip"):
        print(f"{CKPT}/latest.zip 에서 이어서 학습")
        model = PPO.load(f"{CKPT}/latest", env=env, device="cpu", learning_rate=LR_FINETUNE,
                         target_kl=0.02, **common)
    elif "--scratch" in sys.argv or not os.path.exists("fr5_bc.zip"):
        print("처음부터 학습")
        model = PPO("MlpPolicy", env, learning_rate=3e-4, policy_kwargs=dict(net_arch=[256, 256], log_std_init=-1.5),
                    **common)
    else:
        print("fr5_bc.zip 에서 이어서 미세조정")
        model = PPO.load("fr5_bc", env=env, device="cpu", learning_rate=LR_FINETUNE, target_kl=0.02, **common)
        model.policy.log_std.data.fill_(LOG_STD_INIT)
    evalcb = EvalCallback(eval_env, n_eval_episodes=30, eval_freq=max(20_480 // n_envs, 1), deterministic=True,
                          best_model_save_path=CKPT, log_path=CKPT)
    model.learn(steps, callback=[SuccessLog(), SaveLatest(), evalcb], progress_bar=True)
    model.save("fr5_skewer_ppo")
