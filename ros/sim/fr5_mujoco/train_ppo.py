"""FR5 꼬치 꿰기 PPO 학습. 로봇 여러 대 = 환경 여러 개를 프로세스로 병렬 실행.

순서
  python3 collect_demos.py     # 1) 전문가 시연 수집 → demos.npz
  python3 bc_pretrain.py       # 2) 모방학습 + DAgger → fr5_bc.zip
  python3 train_ppo.py         # 3) BC 모델에서 이어서 PPO 미세조정 → fr5_skewer_ppo.zip

사용법: python3 train_ppo.py [스텝=1000000] [병렬 환경 수=env_rules.yaml] [--scratch] [--resume] [--no-noise] [--act-noise=0.3] [--init=모델.zip] [--tag=이름]
  --act-noise=X: 학습 환경에 행동 노이즈를 넣는다. 에피소드마다 표준편차를 0~X 에서 뽑아 정책의 행동에 더한다(fr5_env.py 의 act_noise).
              평가용 환경(eval/success_rate, best_model 선정)에는 넣지 않는다. 노이즈 0.3 에 강하게 하려면 0.3 을 권장.
  --init=PATH: BC 대신 이 모델(예: fr5_skewer_ppo.zip)에서 이어서 학습. 탐색 표준편차 초기화는 하지 않는다.
  --tag=NAME : 저장 위치를 checkpoints_rand_NAME/ 과 fr5_skewer_ppo_NAME.zip 으로 바꾼다. 이미 있는 결과를 덮어쓰지 않으려면 꼭 붙일 것.
  --scratch : BC 없이 처음부터 학습 (비교용, 꿰기 단계에서 막힐 가능성이 큼)
  --resume  : checkpoints_rand/latest.zip 에서 이어서 학습 (PC 가 꺼졌을 때)
  --no-noise: 카메라 인식 오차 노이즈 없이 학습 (기본은 노이즈를 섞는다. fr5_env.py 의 DEFAULT_PERC_NOISE:
              목표 과일의 인식 위치 0~5mm·방향 ±20도 오차, 에피소드의 30%는 집은 뒤에도 위치 오차가 남음.
              정책 관측과 전문가만 어긋난 값을 보고, 보상과 성공 판정은 정답 기준)
환경: LIMO 키트박스의 과일을 하나씩 집고, 5개를 다 쓰면 새로 채운다 (fr5_env.py 의 layout="kit").
확인: tensorboard --logdir runs
  rollout/success_rate = 탐색 노이즈를 섞은 학습 중 성공률,  eval/success_rate = 결정론적 정책의 진짜 성공률
  최고 성공률 모델은 checkpoints_rand/best_model.zip 에 저장된다.
"""
import csv
import os
import sys
import time

from stable_baselines3 import PPO
from stable_baselines3.common.callbacks import BaseCallback, EvalCallback
from stable_baselines3.common.env_util import make_vec_env
from stable_baselines3.common.vec_env import SubprocVecEnv

from env_rules import load_rules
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


DIAG_FIELDS = ["timesteps", "target", "lying", "success", "stage", "end_reason", "steps", "perc_pos_err", "perc_yaw_err",
               "perc_after_grasp", "min_dxy", "final_dxy", "max_lift", "grasp_steps"]


class EpisodeCSV(BaseCallback):
    """에피소드가 끝날 때마다 과일·자세·인식 오차·실패 단계·오차값을 CSV 한 줄로 저장한다 (학습 신호가 아니라 진단용).
    분석: python3 analyze_episodes.py [csv]"""

    def __init__(self, path):
        super().__init__()
        self.path = path

    def _on_training_start(self):
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        new = not os.path.exists(self.path)
        self.f = open(self.path, "a", newline="")
        self.w = csv.DictWriter(self.f, fieldnames=DIAG_FIELDS, extrasaction="ignore")
        if new:
            self.w.writeheader()

    def _on_step(self):
        for info, d in zip(self.locals["infos"], self.locals["dones"]):
            if d and "stage" in info:
                self.w.writerow(dict(info, timesteps=self.num_timesteps, success=int(bool(info.get("is_success")))))
        return True

    def _on_rollout_end(self):
        self.f.flush()

    def _on_training_end(self):
        self.f.close()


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
    n_envs = int(args[1]) if len(args) > 1 else load_rules()["training"]["train_envs"]   # 메모리 때문에 작게 (env_rules.yaml)
    opt = lambda name: next((a.split("=", 1)[1] for a in sys.argv if a.startswith(f"--{name}=")), None)
    act_noise = float(opt("act-noise") or 0.0)
    tag = opt("tag")
    OUT = f"fr5_skewer_ppo_{tag}" if tag else "fr5_skewer_ppo"
    if tag:
        CKPT = f"checkpoints_rand_{tag}"
    kw = dict(env_kwargs=dict(perc_noise=None if "--no-noise" in sys.argv else DEFAULT_PERC_NOISE))
    print("인식 오차 노이즈:", kw["env_kwargs"]["perc_noise"] or "없음")
    print("학습 환경 행동 노이즈 최대:", act_noise or "없음", "| 저장:", CKPT, OUT)
    env_kw = dict(env_kwargs=dict(kw["env_kwargs"], act_noise=act_noise))      # 학습 환경에만 행동 노이즈
    env = make_vec_env(FR5SkewerEnv, n_envs=n_envs, vec_env_cls=SubprocVecEnv, **env_kw)
    eval_env = make_vec_env(FR5SkewerEnv, n_envs=1, **kw)     # 결정론적 평가 전용 (같은 노이즈 조건)
    common = dict(n_steps=512, batch_size=1024, tensorboard_log="runs", verbose=1)
    if "--resume" in sys.argv and os.path.exists(f"{CKPT}/latest.zip"):
        print(f"{CKPT}/latest.zip 에서 이어서 학습")
        model = PPO.load(f"{CKPT}/latest", env=env, device="cpu", learning_rate=LR_FINETUNE,
                         target_kl=0.02, **common)
    elif opt("init"):
        print(f"{opt('init')} 에서 이어서 미세조정")
        model = PPO.load(opt("init"), env=env, device="cpu", learning_rate=LR_FINETUNE, target_kl=0.02, **common)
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
    model.learn(steps, callback=[SuccessLog(), SaveLatest(), EpisodeCSV(f"logs/episodes_{time.strftime('%Y%m%d_%H%M%S')}.csv"), evalcb], progress_bar=True)
    model.save(OUT)
