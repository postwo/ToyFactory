"""LIMO 키트박스에 과일 5개가 담긴 장면을 뷰어로 본다. 실행할 때마다 바뀐다.
사용법: python3 view_random.py [시드]"""
import sys

import mujoco.viewer

from fr5_env import FR5SkewerEnv

if __name__ == "__main__":
    env = FR5SkewerEnv()
    env.reset(seed=int(sys.argv[1]) if len(sys.argv) > 1 else None, options={"n_stacked": 0})
    mujoco.viewer.launch(env.model, env.data)
