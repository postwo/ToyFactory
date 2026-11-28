"""로봇 N대(기본 18대)가 전문가 정책으로 과일을 꽂는 모습을 한 화면에서 본다.

사용법: python3 view_multi.py [대수]
화면용 장면(multi_scene.py)은 그리기만 하고, 물리는 환경 N개를 따로 돌려 자세를 복사한다. 한 프로세스라 대수가 많으면 실시간보다 느리다.
"""
import sys
import time

import mujoco
import mujoco.viewer

from fr5_env import FR5SkewerEnv, expert_action
from multi_scene import cell_origin, make_model


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 18
    envs = [FR5SkewerEnv() for _ in range(n)]
    for i, e in enumerate(envs):
        e.reset(seed=i)
    disp = make_model(n)
    ddata = mujoco.MjData(disp)
    single = envs[0].model
    joints = []                                     # (셀, 환경 qpos 시작, 폭, 화면 qpos 시작)
    for c in range(n):
        for j in range(single.njnt):
            w = 7 if single.jnt_type[j] == mujoco.mjtJoint.mjJNT_FREE else 1
            joints.append((c, single.jnt_qposadr[j], w, disp.jnt_qposadr[disp.joint(f"r{c}_{single.joint(j).name}").id]))

    def sync():
        for c, qa, w, da in joints:
            q = envs[c].data.qpos[qa:qa + w].copy()
            if w == 7:
                q[:3] += cell_origin(c, n)
            ddata.qpos[da:da + w] = q
        for c, e in enumerate(envs):                # 키트·LIMO·꼬챙이의 흔든 위치
            for name, (bid, _, _) in e._nominal.items():
                d = disp.body(f"r{c}_{name}").id
                disp.body_pos[d], disp.body_quat[d] = e.model.body_pos[bid] + cell_origin(c, n), e.model.body_quat[bid]
        mujoco.mj_forward(disp, ddata)

    wins = tries = 0
    with mujoco.viewer.launch_passive(disp, ddata) as v:
        v.cam.lookat[:], v.cam.distance, v.cam.azimuth, v.cam.elevation = (0.4, 0.0, 0.0), 9.0, 90, -50
        print(f"로봇 {n}대", flush=True)
        while v.is_running():
            t0 = time.time()
            for e in envs:
                _, _, term, trunc, info = e.step(expert_action(e))
                if term or trunc:
                    tries, wins = tries + 1, wins + info["is_success"]
                    print(f"성공 {wins}/{tries}", flush=True)
                    e.reset()
            sync()
            v.sync()
            time.sleep(max(0, 0.05 - (time.time() - t0)))


if __name__ == "__main__":
    main()
