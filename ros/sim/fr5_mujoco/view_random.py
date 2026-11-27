"""과일 5개는 키트박스 칸에, 나머지 5개는 틀 안에 무작위로 놓은 장면을 뷰어로 본다. 실행할 때마다 바뀐다.
사용법: python3 view_random.py [시드]"""
import json
import os
import sys

import mujoco
import mujoco.viewer
import numpy as np

from fr5_env import FR5SkewerEnv

HERE = os.path.dirname(os.path.abspath(__file__))
NARROW = ["cracker", "blueberry", "lemon", "kiwi", "strawberry"]    # 폭 3.3cm 이하: 가장 짧은 칸(3.4cm)에 들어감


def kit_info():
    return json.load(open(os.path.join(HERE, "kit_cells.json")))


def reset_with_kit(env, seed=None):
    """과일 5개는 칸에(바닥판 위), 5개는 틀 안에 놓고 초기화한다."""
    pos, info = kit_layout(env, seed), kit_info()
    env.reset(seed=seed, options={"n_stacked": 0, "other_n": 0, "positions": pos})
    for name, p in pos.items():
        if any(np.allclose(p[:2], c) for c in info["centers"]):
            env.data.qpos[env.free_adr[name] + 2] += info["floor"] + 0.0003
    mujoco.mj_forward(env.model, env.data)
    return pos


def kit_layout(env, seed=None):
    """reset() 에 넘길 positions: 칸마다 과일 하나(구멍이 위), 나머지는 틀 안."""
    rng = np.random.default_rng(seed)
    cells = kit_info()["centers"]
    first = str(rng.choice(NARROW))                                  # 초록 끝의 짧은 칸
    rest = [n for n in env.pieces if n != first]
    rng.shuffle(rest)
    pos = {n: (*xy, 0.0, 0) for n, xy in zip([first] + rest[:4], cells)}
    env.np_random = np.random.default_rng(rng.integers(1 << 31))
    for n, xy in zip(rest[4:], env._sample_layout(len(rest) - 4)):
        pos[n] = (*xy, float(rng.uniform(-np.pi, np.pi)), 0)
    return pos


if __name__ == "__main__":
    seed = int(sys.argv[1]) if len(sys.argv) > 1 else None
    env = FR5SkewerEnv()
    reset_with_kit(env, seed)
    mujoco.viewer.launch(env.model, env.data)
