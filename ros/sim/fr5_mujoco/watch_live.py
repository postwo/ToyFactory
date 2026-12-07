"""학습 중인 로봇들을 MuJoCo 뷰어 한 화면에서 실시간 관전한다. (기본 10대)

터미널 1:  python3 train_ppo.py                       (학습)
터미널 2:  python3 watch_live.py                      (10대 관전. checkpoints_rand/latest.zip 을 에피소드마다 새로 불러옴)
          python3 watch_live.py fr5_bc.zip            (특정 모델 파일 보기)
          python3 watch_live.py checkpoints_rand/latest.zip 4   (4대만 보기)
뷰어: 마우스 드래그=시점 회전, 휠=확대/축소, Esc 또는 창 닫기=종료

참고: train_ppo.py 의 환경 10개는 화면 없는 별도 프로세스라 직접 볼 수 없다.
여기서는 같은 정책으로 로봇 N대를 따로 돌려서 multi_scene.py 의 N대 장면에 겹쳐 그린다.
"""
import os
import sys
import time

import mujoco
import mujoco.viewer
import numpy as np
from stable_baselines3 import PPO

from fr5_env import FR5SkewerEnv
from multi_scene import cell_origin, make_model

path = sys.argv[1] if len(sys.argv) > 1 else "checkpoints_rand/latest.zip"
N = int(sys.argv[2]) if len(sys.argv) > 2 else 10
while not os.path.exists(path):
    print(f"{path} 이 생길 때까지 대기 중... (학습이 첫 롤아웃을 끝내면 생김)")
    time.sleep(3)


def load(p):
    return PPO.load(p, device="cpu"), os.path.getmtime(p)


model, mtime = load(path)
envs = [FR5SkewerEnv() for _ in range(N)]
obs = np.stack([e.reset(seed=i)[0] for i, e in enumerate(envs)])
wins = np.zeros(N, int)
tries = np.zeros(N, int)

# 화면용 N대 모델 + 단일 환경 qpos → 화면 qpos 복사 표
disp = make_model(N)
ddata = mujoco.MjData(disp)
single = envs[0].model
copy = []   # (셀, 단일 qpos 시작, 폭, 화면 qpos 시작, 자유관절 여부)
for c in range(N):
    for j in range(single.njnt):
        jt = single.jnt_type[j]
        w = 7 if jt == mujoco.mjtJoint.mjJNT_FREE else 1
        copy.append((c, single.jnt_qposadr[j], w, disp.jnt_qposadr[disp.joint(f"r{c}_{single.joint(j).name}").id], w == 7))


def sync_display():
    for c, qa, w, da, free in copy:
        q = envs[c].data.qpos[qa:qa + w].copy()
        if free:
            q[:3] += cell_origin(c, N)
        ddata.qpos[da:da + w] = q
    for c, e in enumerate(envs):                  # 키트·LIMO·꼬챙이의 흔든 위치
        for name, (bid, _, _) in e._nominal.items():
            d = disp.body(f"r{c}_{name}").id
            disp.body_pos[d], disp.body_quat[d] = e.model.body_pos[bid] + cell_origin(c, N), e.model.body_quat[bid]
    mujoco.mj_forward(disp, ddata)


print(f"로봇 {N}대 관전 시작. 성공/실패는 에피소드가 끝날 때마다 출력됩니다.")
with mujoco.viewer.launch_passive(disp, ddata) as v:
    v.cam.lookat[:], v.cam.distance, v.cam.azimuth, v.cam.elevation = (0.4, -0.3, 0.0), 6.5, 90, -55
    while v.is_running():
        t0 = time.time()
        acts, _ = model.predict(obs, deterministic=False)   # 학습 중 실제 행동(탐색 노이즈 포함)
        for i, e in enumerate(envs):
            o, r, term, trunc, info = e.step(acts[i])
            obs[i] = o
            if term or trunc:
                tries[i] += 1
                wins[i] += info["is_success"]
                print(f"로봇 {i}: {'성공' if info['is_success'] else '실패'}  ({info['target']})   전체 성공률 {wins.sum()}/{tries.sum()}")
                obs[i] = e.reset()[0]
        sync_display()
        v.sync()
        if (tries.sum() % N == 0) and os.path.getmtime(path) != mtime:   # 학습이 새 모델을 저장했으면 교체
            try:
                model, mtime = load(path)
                print("  → 최신 모델로 갱신")
            except Exception:
                pass                                          # 저장 중이면 다음 스텝에 다시 시도
        time.sleep(max(0, 0.05 - (time.time() - t0)))
