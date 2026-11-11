"""FR5 로봇 셀(로봇 + 모형 10개 + 꼬챙이 받침대)을 N개 격자로 복제한 모델을 만든다. 강화학습용.

사용법
  python3 multi_scene.py            # 10대 장면을 뷰어로 열기
  python3 multi_scene.py 4          # 4대

코드에서
  from multi_scene import make_model, reset_home
  model = make_model(10); data = mujoco.MjData(model); reset_home(model, data)

각 셀의 모든 이름에 접두사 "r0_", "r1_", ... 가 붙는다. (예: r3_j1, r3_lemon, r3_gripper)
셀끼리 겹치지 않도록 SPACING 간격으로 놓는다. 충돌은 같은 셀 안에서만 의미 있다.
"""
import math
import os
import sys

import mujoco
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
SPACING = (1.8, 1.4)   # 셀 간격 x, y (m). 로봇 도달 반경(~0.9m)과 모형 영역을 고려
COLS = 5               # 한 줄에 놓을 셀 수


def cell_origin(i, n):
    cols = min(COLS, n)
    r, c = divmod(i, cols)
    rows = math.ceil(n / cols)
    return ((c - (cols - 1) / 2) * SPACING[0], (r - (rows - 1) / 2) * SPACING[1], 0.0)


def make_model(n=10):
    """N개 셀이 들어간 MjModel 반환."""
    os.chdir(HERE)  # 상대경로(meshes/, textures/) 해석용
    root = mujoco.MjSpec.from_file("world_multi.xml")
    for i in range(n):
        cell = mujoco.MjSpec.from_file("scene.xml")   # 셀마다 새로 읽어야 여러 번 붙일 수 있음
        for g in list(cell.geoms):                      # 바닥은 world_multi.xml 의 것을 공용으로 사용
            if g.name == "floor":
                cell.delete(g)
        for l in list(cell.lights):                     # 조명도 공용 하나만 (셀마다 두면 과노출)
            cell.delete(l)
        frame = root.worldbody.add_frame(pos=cell_origin(i, n))
        root.attach(cell, prefix=f"r{i}_", frame=frame)
    return root.compile()


def reset_home(model, data):
    """모든 셀을 단일 장면의 home 키프레임 자세로 되돌린다."""
    single = mujoco.MjModel.from_xml_path(os.path.join(HERE, "scene.xml"))
    key = single.key("home")
    n = sum(1 for i in range(model.njnt) if model.joint(i).name == "r0_j1" or model.joint(i).name.endswith("_j1"))
    mujoco.mj_resetData(model, data)
    for c in range(n):
        for j in range(single.njnt):
            name = single.joint(j).name
            qa, da = single.jnt_qposadr[j], model.jnt_qposadr[model.joint(f"r{c}_{name}").id]
            width = 7 if single.jnt_type[j] == mujoco.mjtJoint.mjJNT_FREE else 1
            q = key.qpos[qa:qa + width].copy()
            if width == 7:  # 모형 위치는 셀 원점만큼 이동
                q[:3] += cell_origin(c, n)
            data.qpos[da:da + width] = q
        data.ctrl[model.actuator(f"r{c}_a1").id:model.actuator(f"r{c}_a1").id + single.nu] = key.ctrl
    mujoco.mj_forward(model, data)


if __name__ == "__main__":
    import mujoco.viewer
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 10
    model = make_model(n)
    data = mujoco.MjData(model)
    reset_home(model, data)
    print(f"셀 {n}개, 관절 {model.njnt}, 액추에이터 {model.nu}, 모형 body {model.nbody}")
    with mujoco.viewer.launch_passive(model, data) as v:
        v.cam.distance, v.cam.lookat[:] = 4.5, (0, 0, 0)
        while v.is_running():
            mujoco.mj_step(model, data)
            v.sync()
