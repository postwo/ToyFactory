import time
import numpy as np
import mujoco
import mujoco.viewer

# 1. 모델 불러오기 (scene.xml 하나만 불러오면 됨)
model = mujoco.MjModel.from_xml_path("scene.xml")
data = mujoco.MjData(model)

# 2. home 자세로 시작
key_id = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_KEY, "home")
mujoco.mj_resetDataKeyframe(model, data, key_id)

# 3. 자주 쓰는 ID 미리 찾아두기
tcp_id = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_SITE, "tcp")
home_ctrl = data.ctrl.copy()

# 4. 뷰어 띄우고 시뮬레이션 돌리기
with mujoco.viewer.launch_passive(model, data) as viewer:
    start = time.time()
    while viewer.is_running():
        t = time.time() - start

        # 예시: 1번 관절을 좌우로 흔들고, 그리퍼를 열었다 닫기
        data.ctrl[:] = home_ctrl
        data.ctrl[0] = 0.5 * np.sin(t)
        data.ctrl[6] = 0.02 if int(t) % 2 == 0 else 0.0

        mujoco.mj_step(model, data)
        viewer.sync()

        # 그리퍼 끝 위치 출력 (1초마다)
        if int(t * 500) % 500 == 0:
            print("TCP 위치:", np.round(data.site_xpos[tcp_id], 3))

        time.sleep(model.opt.timestep)
