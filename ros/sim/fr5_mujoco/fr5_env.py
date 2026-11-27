"""FR5 꼬치 꿰기 강화학습 환경 (Gymnasium).

과제: 반으로 자른 카드 한 장에는 꼬챙이 한 줄(과일 5개)이 그려져 있다. 꼬챙이(하나)에 카드와 같은 순서(아래→위)로 꿴다.
이 환경은 그 중 "한 개 꿰기" 한 단계를 다룬다. (꼬챙이 개수는 SKEWERS 로 정한다. 여러 개로 늘려도 코드는 그대로 동작)
  - 꼬챙이에 이미 k 개(0~4)가 꽂혀 있고, 이번 목표 모형(10개 중 하나)을 그 위에 하나 더 꿴다.
  1) 목표 모형 위로 이동 → 내려가서 집기(파지)
  2) 들어 올려 꼬챙이 위로 운반
  3) 꼬챙이 끝을 구멍에 맞춰 내려 꿰기 → 그리퍼를 열어 놓기 → 막대를 따라 내려와 쌓임 위에 앉으면 성공
  카드 한 줄의 5개를 순서대로 꿰려면 이 한 단계를 아래에서부터 차례로 5번 이어서 실행한다 (skewer_card.py).

행동 (4차원, -1~1)
  [0:3] 손끝(TCP) xyz 목표 이동량 (최대 MAX_STEP m/스텝). 관절은 IK 로 푼다. 손끝 자세는 아래 방향 고정.
  [3]   그리퍼 (-1 = 열기, +1 = 닫기)
관측 (벡터): 관절각 6, 그리퍼 열림, TCP 위치, 목표 모형 구멍 위치, 상대 벡터들, 목표 모형 one-hot, 파지 여부,
            쌓임 위 안착 높이(rest_z), 목표 구멍과 rest_z 의 차, 꽂힌 개수/5
보상: 접근 + 파지 + 들어올리기 + 꼬챙이 위 정렬 + 삽입 깊이 + 성공 보너스 (상세는 _reward)

물리 메모
  - 그리퍼 판(g_plate)이 TCP 위 3.5cm 에 있어 막대 끝과 부딪히므로, 손으로 쥔 채로는 구멍 중심이 RELEASE_Z 까지만 내려간다.
    거기서 놓으면 모형이 막대를 따라 내려와 쌓임 위에 앉는다.
  - 높은 곳에서 놓을 때 접촉이 뚫리지 않도록 모형에 점성 감쇠(PIECE_DAMPING)를 준다. (실제 물체는 더 빨리 떨어진다)

사용
  env = FR5SkewerEnv(); obs, info = env.reset(seed=0)
  env.reset(options={"target": "kiwi", "stack": ["lemon", "grape"], "skewer": 1, "other_stack": [...]})   # 꽂힌 순서(아래→위)와 이번 목표 지정
  python3 fr5_env.py            # 스크립트 전문가 정책으로 성공률 점검
"""
import json
import os
import sys

import gymnasium as gym
import mujoco
import numpy as np
from gymnasium import spaces

HERE = os.path.dirname(os.path.abspath(__file__))
MAX_STEP = 0.02          # 한 스텝 최대 손끝 이동 (m)
SUBSTEPS = 25            # 스텝당 물리 25번 (0.05s, 20Hz 제어)
REWARD_SCALE = 0.01      # 성공 보너스가 최대 ~3500 이라 그대로 두면 가치함수가 학습 못 함(explained_variance≈0) → step() 이 돌려주는 보상에만 곱함
GRIP_OPEN, GRIP_CLOSE = 0.0, 0.02
SKEWERS = np.array([[0.40, 0.0], [0.54, 0.0]])   # 꼬챙이 받침대 2개 (간격 14cm 는 추정). 여러 개로 늘리면 코드가 그대로 따라간다. build_scene.py 의 SKEWERS 와 같아야 함
SKEWER_XY = SKEWERS[0]                           # 옛 코드 호환용 (첫 번째 꼬챙이)
N_SKEWERS = len(SKEWERS)
ROD_BASE_Z = 0.066       # 막대가 시작되는 높이 (손잡이 윗면, 실측 6.6cm). 첫 모형이 여기에 앉는다
ROD_TOP_Z = 0.235        # 꼬챙이 끝 높이 (실측: 전체 23.5cm = 손잡이 6.6 + 막대 16.9. 과일 5개 높이 합 최대 약 16.5cm)
MAX_STACK = 5            # 꼬챙이 하나에 꽂히는 과일 수 (카드 한 줄)
RELEASE_Z = ROD_TOP_Z - 0.035        # 손에 쥔 채 내려갈 수 있는 구멍 중심 최저 높이 (그리퍼 판이 막대 끝에 닿지 않는 한계). 여기서 놓는다
# 학습용 카메라 인식 오차 (FR5SkewerEnv(perc_noise=...) 에 그대로 넘김). 가상 카메라 인식 시험의 오차(위치 평균 2mm·최대 7.8mm, 방향 평균 17도)를 덮는 값
DEFAULT_PERC_NOISE = {"pos": 0.005, "yaw": float(np.deg2rad(20)), "after_grasp": 0.3}
MAX_ROLL_STEP = 0.15    # 한 스텝에 손목을 (닫히는 방향 축으로) 굴릴 수 있는 최대 각도 (rad)
ROLL_LIM = np.deg2rad(105)  # 손목 굴림 한계. 90도면 도구가 수평(앞쪽 +x)을 향해 쓰러진 과일의 구멍이 수직이 된다
ROLL_GOAL = np.pi / 2
Z_ROLL = ROD_TOP_Z + 0.06            # 쥔 과일을 이 높이(구멍 중심) 이상으로 올린 뒤 손목을 굴린다 (막대 끝 6cm 위 여유)
LIE_RELEASE_DEPTH = 0.020  # 쓰러진 과일: 막대 끝이 구멍 안으로 이만큼 들어가면 놓는다 (m)
LIE_GRASP_DZ = 0.0       # 쓰러진 과일을 집을 때 손끝(TCP) 높이 = 구멍 높이 + 이 값 (서 있는 과일은 +6mm)
MAX_YAW_STEP = 0.25     # 한 스텝에 그리퍼를 돌릴 수 있는 최대 각도 (rad, 약 14도)
YAW_LIM = np.deg2rad(100)   # 그리퍼 회전 한계 (손목은 이보다 훨씬 더 돈다)
PIECE_DAMPING = 0.6      # 모형 이동 감쇠 (N·s/m). 높은 곳에서 놓을 때 아래 모형을 뚫고 내려가는 것을 막는다
WS_LOW, WS_HIGH = np.array([0.15, -0.45, 0.008]), np.array([0.75, 0.15, 0.45])  # 손끝 작업 공간
READY_TCP = np.array([0.46, -0.29, 0.22])       # 시작 시 손끝 위치(모형들 위)
READY_Q = np.array([-0.37, -1.66, -1.59, -1.45, 1.57, 0.09])  # IK 초기값 (팔꿈치가 위로 올라간 자세)
# 무작위 배치: 틀(골판지 34 x 27.5cm, build_scene.py 의 BOARD_*) 안쪽 벽에서 4.5cm 이상 떨어진 영역. 손가락을 벌린 폭이 벽에 닿지 않게
LAYOUT_X, LAYOUT_Y = (0.285, 0.535), (-0.3525, -0.1675)
MIN_GAP = 0.065          # 모형 사이 최소 거리. 틀 안에 10개가 들어가고, 벌린 손가락(바깥 반폭 4.1cm)이 옆 모형(반폭 1.8cm)에 닿지 않는 값


def _Rz(a):
    c, s_ = np.cos(a), np.sin(a)
    return np.array([[c, -s_, 0.0], [s_, c, 0.0], [0.0, 0.0, 1.0]])


def _Rx(a):
    c, s_ = np.cos(a), np.sin(a)
    return np.array([[1.0, 0.0, 0.0], [0.0, c, -s_], [0.0, s_, c]])


class FR5SkewerEnv(gym.Env):
    metadata = {"render_modes": ["rgb_array"], "render_fps": 20}

    def __init__(self, render_mode=None, max_steps=450, jitter=0.01, layout="random", rand_yaw=True, perc_noise=None, lie_prob=0.5, act_noise=0.0):
        """layout="random": 매 에피소드 모형을 영역(LAYOUT_X/Y) 안에 무작위로 배치 (카메라가 위치를 알려주는 상황).
        layout="fixed": 원래 고정 배치에 ±jitter 만 흔듦.
        rand_yaw=True: 과일의 방향(위에서 본 회전각)도 전체 범위에서 무작위로 하고, 그리퍼의 시작 방향도 무작위로 한다.
        lie_prob: 바닥 과일이 쓰러져(얼굴이 위, 구멍이 수평) 놓일 확률. 나머지는 세워져(구멍이 수직) 놓인다. 평평한 바닥에서 안정한 자세는 이 두 가지뿐이다.
        perc_noise: 카메라 인식 오차를 흉내 낸다. 매 에피소드 목표 과일의 인식 위치·방향에 오차를 섞어 관측과 전문가만 어긋난 값을 보게 한다
          (실제 위치와 보상은 정답 기준). 예: {"pos": 0.005, "yaw": np.deg2rad(20), "after_grasp": 0.0}
          pos = 위치 오차 최대(m, 0~pos 균일, 방향 무작위), yaw = 방향 오차 최대(rad, ±균일),
          after_grasp = 집은 뒤에도 위치 오차가 남는 에피소드의 비율 (0~1). reset(options=)로 직접 준 값이 있으면 그것이 우선한다.
        act_noise: 행동 노이즈 최대 크기(표준편차). 0 이면 끈다(기본). 0보다 크면 매 에피소드 표준편차를 0~act_noise 에서 균일하게 뽑고,
          매 스텝 정책의 행동에 평균 0 정규분포 오차를 더한 뒤 -1~1 로 잘라 로봇에 준다 (eval_noise.py 의 평가 노이즈와 같은 방식).
          로봇 명령이 흔들려도 꿰도록 학습시키려는 용도이며, 평가용 환경에는 켜지 않는다.
        """
        assert layout in ("random", "fixed")
        self.act_noise, self._act_sigma = float(act_noise), 0.0
        self.render_mode, self.max_steps, self.jitter, self.layout, self.rand_yaw = render_mode, max_steps, jitter, layout, rand_yaw
        self.perc_noise = dict(perc_noise) if perc_noise else None
        self.lie_prob = float(lie_prob)
        self.lying = {}                              # 과일 이름 → 0(서 있음) / +1·-1(쓰러짐, 얼굴이 위·아래)
        self.model = mujoco.MjModel.from_xml_path(os.path.join(HERE, "scene.xml"))
        self.data = mujoco.MjData(self.model)
        self._ik = mujoco.MjData(self.model)       # IK 계산 전용 (실제 시뮬레이션 상태를 건드리지 않음)
        m = self.model
        info = json.load(open(os.path.join(HERE, "pieces_info.json")))
        self.pieces = list(info.keys())
        self.hz = {n: info[n]["half_h"] for n in self.pieces}            # 모형 반높이 (구멍은 위아래로 관통)
        self.hole_z = {n: info[n]["hole_z"] for n in self.pieces}        # 몸체 중심 대비 구멍 사이트 높이
        self.hole_x = {n: info[n]["hole_x"] for n in self.pieces}
        self.half_t = {n: info[n]["half_t"] for n in self.pieces}        # 반두께 (쓰러졌을 때 중심 높이)
        self.arm_adr = [m.jnt_qposadr[m.joint(f"j{i}").id] for i in range(1, 7)]
        self.arm_dof = [m.jnt_dofadr[m.joint(f"j{i}").id] for i in range(1, 7)]
        self.grip_adr = m.jnt_qposadr[m.joint("finger_left").id]
        self.free_adr = {n: m.jnt_qposadr[m.joint(f"{n}_joint").id] for n in self.pieces}
        self.free_dof = {n: m.jnt_dofadr[m.joint(f"{n}_joint").id] for n in self.pieces}
        for n in self.pieces:                                            # 낙하 속도 제한 (접촉 뚫림 방지)
            m.dof_damping[self.free_dof[n]:self.free_dof[n] + 3] = PIECE_DAMPING
        self.body_id = {n: m.body(n).id for n in self.pieces}
        self.tcp_id = m.site("tcp").id
        self.site_id = {n: m.site(f"{n}_site").id for n in self.pieces}
        self.finger_geoms = {m.geom("lf").id, m.geom("rf").id}
        self.piece_geoms = {n: {g for g in range(m.ngeom) if m.body(m.geom_bodyid[g]).name == n and m.geom_group[g] == 3}
                            for n in self.pieces}
        self.skewer = 0                              # 지금 꿰고 있는 꼬챙이 번호
        self.stacks, self.tops = [[] for _ in range(N_SKEWERS)], [ROD_BASE_Z] * N_SKEWERS   # 꼬챙이별 꽂힌 순서(아래→위)와 맨 위 높이
        self.on_step = None                          # step() 마다 부르는 함수 (뷰어 갱신 등)
        self.perc_err = np.zeros(2)                  # 카메라가 알려준 목표 위치의 오차 (x, y 미터). 실제 위치는 그대로, 관측과 전문가만 이만큼 어긋난 값을 본다
        self.perc_yaw = 0.0                          # 카메라가 알려준 목표 모형 방향의 오차 (rad). 집기 전의 방향 맞추기에만 쓴다
        self.perc_err_after_grasp = False            # True 면 집은 뒤에도 오차가 남음 (False: 집은 뒤엔 정확한 위치를 안다고 가정)
        mujoco.mj_resetDataKeyframe(m, self.data, 0)
        mujoco.mj_forward(m, self.data)
        # 도구가 아래를 향하는 자세. 그리퍼는 좌우 대칭이라 도구 z축으로 180° 돌려 6번 관절이 한계에 걸리지 않게 함
        self.rot_des = self.data.site_xmat[self.tcp_id].reshape(3, 3).copy() * np.array([-1, -1, 1])
        self.rot_base = self.rot_des.copy()                    # 그리퍼 회전 0 일 때의 자세
        self.yaw_cmd = 0.0
        self.roll_cmd = 0.0
        self.action_space = spaces.Box(-1, 1, (6,), np.float32)   # [x, y, z, 그리퍼 열고닫기, 그리퍼 회전(yaw), 손목 굴림(roll)]
        n_obs = len(self._obs_vec(0))
        self.observation_space = spaces.Box(-np.inf, np.inf, (n_obs,), np.float32)
        self._renderer = None

    # ---------- IK ----------
    def _solve_ik(self, target, q0, iters=10):
        m, d = self.model, self._ik
        q = q0.copy()
        for _ in range(iters):
            d.qpos[self.arm_adr] = q
            mujoco.mj_kinematics(m, d)
            mujoco.mj_comPos(m, d)
            R = d.site_xmat[self.tcp_id].reshape(3, 3)
            rot_err = 0.5 * sum(np.cross(R[:, k], self.rot_des[:, k]) for k in range(3))
            e = np.concatenate([target - d.site_xpos[self.tcp_id], rot_err])
            jp, jr = np.zeros((3, m.nv)), np.zeros((3, m.nv))
            mujoco.mj_jacSite(m, d, jp, jr, self.tcp_id)
            J = np.vstack([jp, jr])[:, self.arm_dof]
            q = q + 0.7 * J.T @ np.linalg.solve(J @ J.T + 1e-4 * np.eye(6), e)
            q = np.clip(q, m.jnt_range[:6, 0], m.jnt_range[:6, 1])
        return q

    # ---------- 상태 ----------
    @property
    def skewer_xy(self):
        """지금 꿰고 있는 꼬챙이의 x, y."""
        return SKEWERS[self.skewer]

    @property
    def stack(self):
        return self.stacks[self.skewer]

    @property
    def _stack_top(self):
        return self.tops[self.skewer]

    def on_rods(self):
        """꼬챙이마다 꽂힌 순서(아래→위) 목록."""
        return [list(x) for x in self.stacks]

    def tcp(self):
        return self.data.site_xpos[self.tcp_id].copy()

    def site(self, name=None):
        return self.data.site_xpos[self.site_id[name or self.target]].copy()

    def tool_yaw(self):
        """그리퍼가 실제로 돌아가 있는 각도 (rad, 위에서 봤을 때 반시계 +). 명령값이 아니라 시뮬레이션 상의 실제 자세."""
        xa, xb = self.data.site_xmat[self.tcp_id].reshape(3, 3)[:, 0], self.rot_base[:, 0]    # 닫히는 축(굴림 축)은 굴려도 안 변하므로 이것으로 yaw 를 잰다
        return float(np.arctan2(xb[0] * xa[1] - xb[1] * xa[0], xb[0] * xa[0] + xb[1] * xa[1]))

    def tool_roll(self):
        """손목이 닫히는 방향 축(도구 x축)으로 굴러간 각도 (rad). 0 = 도구가 아래, +90도 = 도구가 앞(+x)을 향한 수평."""
        R = self.data.site_xmat[self.tcp_id].reshape(3, 3)
        B = _Rz(self.tool_yaw()) @ self.rot_base
        return float(np.arctan2(R[:, 1] @ B[:, 2], R[:, 1] @ B[:, 1]))

    def is_lying(self, name=None):
        """과일이 쓰러져 놓여 있는가 (놓인 자세로 정한 값. 손목을 굴려 들고 가는 동안 구멍이 세워져도 바뀌지 않는다. 재시도 때는 restart_attempt 가 실제 자세로 다시 정한다)."""
        return bool(self.lying.get(name or self.target, 0))

    def hole_axis(self, name=None):
        """모형의 구멍이 뚫린 방향(단위 벡터, 월드). 서 있으면 수직(0,0,1), 쓰러졌으면 수평."""
        ax = self.data.xmat[self.body_id[name or self.target]].reshape(3, 3)[:, 2].copy()
        if ax[2] < -1e-3 or (abs(ax[2]) <= 1e-3 and (ax[0] < -1e-3 or (abs(ax[0]) <= 1e-3 and ax[1] < 0))):
            ax = -ax                                  # 구멍은 관통이라 축의 부호를 구분할 수 없다: 위쪽(없으면 +x쪽)을 +로 통일
        return ax

    def piece_yaw(self, name=None):
        """모형이 위에서 봤을 때 돌아가 있는 각도 (rad)."""
        R = self.data.xmat[self.body_id[name or self.target]].reshape(3, 3)
        return float(np.arctan2(R[1, 0], R[0, 0]))

    def yaw_error(self, name=None):
        """그리퍼를 얼마나 더 돌려야 모형의 얇은 쪽을 잡는가 (rad). 모형은 180도 대칭이라 가장 가까운 쪽으로, 회전 한계 안에서 고른다."""
        psi = self.tool_yaw()
        th = self.piece_yaw(name)
        if self.is_lying(name):                       # 쓰러진 과일은 폭 방향(몸체 x축)으로 쥔다: 닫히는 축이 구멍 방향과 수직이어야 그 축으로 손목을 굴려 구멍을 세울 수 있다
            th += np.pi / 2
        if self.perc_yaw and (name is None or name == getattr(self, "target", None)) and not getattr(self, "_grasp", False):
            th += self.perc_yaw                       # 카메라가 알려준 방향 (오차 포함)
        e = (th - psi + np.pi / 2) % np.pi - np.pi / 2
        for cand in (e, e - np.pi if e > 0 else e + np.pi):
            if abs(psi + cand) <= YAW_LIM:
                return float(cand)
        return float(np.clip(e, -YAW_LIM - psi, YAW_LIM - psi))

    def perceived_site(self, name=None):
        """목표 모형 구멍 위치를 '카메라가 알려준 값'으로 본 것 (실제 + perc_err). 오차가 0 이면 site() 와 같다."""
        s = self.site(name)
        if self.perc_err.any() and (name is None or name == getattr(self, "target", None)) \
                and (not getattr(self, "_grasp", False) or self.perc_err_after_grasp):
            s[:2] += self.perc_err
        return s

    def hole_sign(self, name=None):
        """모형이 지금 위아래가 뒤집혀 있으면 -1 (구멍이 수직이고 몸체 z축이 아래를 향함), 아니면 +1. 쓰러졌다가 굴려서 꽂은 과일은 뒤집혀 앉을 수 있다."""
        n = name or getattr(self, "target", self.pieces[0])
        r22 = self.data.xmat[self.body_id[n]].reshape(3, 3)[2, 2]
        return -1.0 if r22 < -0.5 else 1.0

    def rest_z(self, name=None):
        """목표 모형이 쌓임 위에 앉았을 때의 구멍 중심 높이. 뒤집혀 앉으면 구멍 중심이 몸체 중심의 반대쪽에 있으므로 그만큼 고쳐 계산한다."""
        n = name or getattr(self, "target", self.pieces[0])
        return self._stack_top + self.hz[n] + self.hole_z[n] * self.hole_sign(n)

    def grasped(self):
        ids = self.piece_geoms[self.target]
        touched = set()
        for c in self.data.contact[:self.data.ncon]:
            a, b = c.geom1, c.geom2
            if a in ids and b in self.finger_geoms:
                touched.add(b)
            elif b in ids and a in self.finger_geoms:
                touched.add(a)
        return len(touched) == 2

    def _obs_vec(self, _=None):
        d = self.data
        tgt = getattr(self, "target", self.pieces[0])
        tcp, site = self.tcp(), self.perceived_site(tgt)
        tip = np.array([*self.skewer_xy, ROD_TOP_Z])
        onehot = np.zeros(len(self.pieces))
        onehot[self.pieces.index(tgt)] = 1
        rz = self.rest_z(tgt)
        return np.concatenate([
            d.qpos[self.arm_adr], [d.qpos[self.grip_adr] / GRIP_CLOSE], tcp, site, site - tcp,
            tip - site, self.skewer_xy - site[:2], onehot, [float(getattr(self, "_grasp", False))],
            [rz, site[2] - rz, len(self.stack) / MAX_STACK],
            [self.tool_yaw(), self.yaw_error(tgt)],
            [float(self.is_lying(tgt))], self.hole_axis(tgt), [self.tool_roll()]]).astype(np.float32)

    def _sample_layout(self, n):
        """서로 MIN_GAP 이상 떨어진 (x, y) 를 n 개 뽑는다. 못 뽑으면 처음부터 다시."""
        lo, hi = np.array([LAYOUT_X[0], LAYOUT_Y[0]]), np.array([LAYOUT_X[1], LAYOUT_Y[1]])
        while True:
            pts = []
            for _ in range(n):
                for _try in range(100):
                    p = self.np_random.uniform(lo, hi)
                    if all(np.linalg.norm(p - q) >= MIN_GAP for q in pts):
                        pts.append(p)
                        break
                else:
                    break
            if len(pts) == n:
                return pts

    def _set_yaw(self, name, yaw):
        a = self.free_adr[name]
        self.data.qpos[a + 3:a + 7] = [np.cos(yaw / 2), 0.0, 0.0, np.sin(yaw / 2)]
        self.lying[name] = 0

    def _lay_down(self, name, yaw, sign):
        """과일을 쓰러뜨린다: 몸체 x축 둘레로 sign*90도 굴려 얼굴이 위(+1)나 아래(-1)를 보게 하고, 위에서 본 방향은 yaw. 구멍은 수평이 된다."""
        a = self.free_adr[name]
        qz = np.array([np.cos(yaw / 2), 0.0, 0.0, np.sin(yaw / 2)])
        qx = np.array([np.cos(sign * np.pi / 4), np.sin(sign * np.pi / 4), 0.0, 0.0])
        w1, x1, y1, z1 = qz
        w2, x2, y2, z2 = qx
        self.data.qpos[a + 3:a + 7] = [w1 * w2 - x1 * x2 - y1 * y2 - z1 * z2, w1 * x2 + x1 * w2 + y1 * z2 - z1 * y2,
                                       w1 * y2 - x1 * z2 + y1 * w2 + z1 * x2, w1 * z2 + x1 * y2 - y1 * x2 + z1 * w2]
        self.data.qpos[a + 2] = self.half_t[name] + 0.0005          # 얼굴로 눕는다: 중심 높이 = 반두께
        self.lying[name] = int(sign)

    def _put_on_rod(self, name, top, yaw=0.0, skewer=0):
        """모형을 막대에 꿰어 높이 top 위에 앉힌다 (구멍이 막대 축에 오도록). 새 맨 위 높이를 돌려준다."""
        a = self.free_adr[name]
        off = _Rz(yaw) @ np.array([self.hole_x[name], 0.0, 0.0])
        self.data.qpos[a:a + 3] = [SKEWERS[skewer][0] - off[0], SKEWERS[skewer][1] - off[1], top + self.hz[name] + 0.0005]
        self._set_yaw(name, yaw)
        return top + 2 * self.hz[name]

    def _set_stacks(self, stacks):
        """stacks[k] = k 번 꼬챙이에 미리 꽂아 둘 모형들(아래→위)."""
        self.stacks = [list(x) for x in stacks]
        for k, names in enumerate(self.stacks):
            top = ROD_BASE_Z
            for n in names:
                top = self._put_on_rod(n, top, self.np_random.uniform(-np.pi, np.pi) if self.rand_yaw else 0.0, k)
            self.tops[k] = top

    # ---------- Gym ----------
    def reset(self, seed=None, options=None):
        super().reset(seed=seed)
        if self.act_noise > 0:                        # 꺼져 있으면 난수를 뽑지 않아 기존 에피소드 배치가 그대로 재현된다
            self._act_sigma = float(self.np_random.uniform(0.0, self.act_noise))
        m, d = self.model, self.data
        mujoco.mj_resetDataKeyframe(m, d, 0)
        opts = options or {}
        if "target" in opts:                          # 지정: 꿸 꼬챙이 번호, 그 꼬챙이에 꽂힌 순서(아래→위), 이번 목표, 다른 꼬챙이에 꽂힌 순서
            target, stack = opts["target"], list(opts.get("stack", []))
            skewer, other = int(opts.get("skewer", 0)), list(opts.get("other_stack", []))
        else:                                         # 무작위: 꼬챙이 하나를 고르고, 거기에 이미 꽂힌 개수 0~MAX_STACK-1
            skewer = int(opts.get("skewer", self.np_random.integers(0, N_SKEWERS)))
            k = int(opts.get("n_stacked", self.np_random.integers(0, MAX_STACK)))
            if N_SKEWERS == 1:
                n_other = 0
            elif "other_n" in opts:                     # 다른 꼬챙이는 (카드 순서상 먼저 끝냈다면) 가득 차 있거나 비어 있거나 중간
                n_other = int(opts["other_n"])
            else:
                n_other = MAX_STACK if self.np_random.random() < 0.5 else int(self.np_random.integers(0, MAX_STACK + 1))
            order = [self.pieces[i] for i in self.np_random.permutation(len(self.pieces))]
            stack, other, target = order[:k], order[k:k + n_other], order[k + n_other]
        assert target not in stack and target not in other and len(stack) < MAX_STACK, "목표가 이미 꽂혀 있거나 꼬챙이가 가득 참"
        self.skewer = skewer
        stacks = [[] for _ in range(N_SKEWERS)]
        stacks[skewer] = stack
        if N_SKEWERS > 1:
            stacks[(skewer + 1) % N_SKEWERS] = other
        else:
            other = []
        loose = [n for n in self.pieces if n not in stack and n not in other]       # 바닥에 놓인 모형들
        yaws = dict(opts.get("yaws", {}))             # 모형별 방향 지정 {이름: rad}. 없으면 무작위(rand_yaw) 또는 0
        lie = dict(opts.get("lying", {}))             # 모형별 자세 지정 {이름: 0(서 있음) | +1·-1(쓰러짐)}. 없으면 lie_prob 로 무작위
        if opts.get("positions"):                     # 카메라가 알려준 위치를 그대로 사용 {모형이름: (x, y) | (x, y, 방향rad) | (x, y, 방향rad, 쓰러짐 여부)}
            for n, p in opts["positions"].items():
                if n in loose:
                    d.qpos[self.free_adr[n]:self.free_adr[n] + 2] = p[:2]
                    if len(p) > 2:
                        yaws[n] = p[2]
                    if len(p) > 3:
                        lie[n] = 1 if p[3] else 0
        elif self.layout == "random":                 # 바닥 모형들을 영역 안에 서로 떨어뜨려 무작위 배치
            for n, xy in zip(loose, self._sample_layout(len(loose))):
                d.qpos[self.free_adr[n]:self.free_adr[n] + 2] = xy
        else:                                         # 고정 배치에서 조금만 흔듦
            for n in loose:
                d.qpos[self.free_adr[n]:self.free_adr[n] + 2] += self.np_random.uniform(-self.jitter, self.jitter, 2)
        self.lying = {}
        for n in loose:                               # 바닥 모형의 방향과 자세
            yaw = yaws[n] if n in yaws else (self.np_random.uniform(-np.pi, np.pi) if self.rand_yaw else 0.0)
            sign = lie[n] if n in lie else (int(self.np_random.choice([-1, 1])) if self.np_random.random() < self.lie_prob else 0)
            if sign:
                self._lay_down(n, yaw, sign)
            else:
                self._set_yaw(n, yaw)
        self._set_stacks(stacks)
        self.target = target
        nz = self.perc_noise
        if nz and "perception_error" not in opts:       # 학습용 인식 오차: 크기 0~pos 균일
            opts = dict(opts, perception_error=float(self.np_random.uniform(0, nz.get("pos", 0.0))))
        if nz and "perception_yaw_error" not in opts:
            opts = dict(opts, perception_yaw_error=float(self.np_random.uniform(-nz.get("yaw", 0.0), nz.get("yaw", 0.0))))
        if nz and "perception_error_after_grasp" not in opts:
            opts = dict(opts, perception_error_after_grasp=bool(self.np_random.random() < nz.get("after_grasp", 0.0)))
        pe = opts.get("perception_error", 0.0)           # 크기(미터)만 주면 방향은 무작위, (ex, ey) 를 주면 그대로
        if np.isscalar(pe):
            ang = self.np_random.uniform(0, 2 * np.pi)
            pe = (pe * np.cos(ang), pe * np.sin(ang))
        self.perc_err = np.asarray(pe, np.float64)
        self.perc_err_after_grasp = bool(opts.get("perception_error_after_grasp", False))
        self.perc_yaw = float(opts.get("perception_yaw_error", 0.0))
        self.yaw_cmd = float(self.np_random.uniform(-np.pi / 2, np.pi / 2)) if self.rand_yaw else 0.0   # 그리퍼 시작 방향도 무작위
        self.roll_cmd = 0.0
        self.rot_des = _Rz(self.yaw_cmd) @ self.rot_base
        q = self._solve_ik(READY_TCP + self.np_random.uniform(-0.02, 0.02, 3), READY_Q, iters=300)
        d.qpos[self.arm_adr] = q
        d.ctrl[:6], d.ctrl[6] = q, GRIP_OPEN
        self.q_cmd, self.tcp_cmd, self.g_cmd = q.copy(), None, GRIP_OPEN
        for _ in range(100):
            d.qfrc_applied[self.arm_dof] = d.qfrc_bias[self.arm_dof]
            mujoco.mj_step(m, d)
        self.tcp_cmd = self.tcp()
        self.t, self._grasp, self._z0 = 0, False, self.site()[2]
        self._reset_track()
        return self._obs_vec(), {"target": self.target, "stack": list(self.stack), "skewer": self.skewer}

    def step(self, action):
        act = np.clip(np.asarray(action, np.float64), -1, 1)
        if self._act_sigma > 0:
            act = np.clip(act + self.np_random.normal(0.0, self._act_sigma, act.shape), -1, 1)
        a = np.zeros(6)
        a[:len(act)] = act                              # 4~5차원 행동(회전·굴림 없음)도 받는다
        # 회전 명령은 누적하지 않고 '현재 실제 각도 + 이번 스텝 변화량'으로 준다 (손목이 명령보다 늦게 따라와서, 누적하면 앞서 나가 진동한다)
        self.yaw_cmd = float(np.clip(self.tool_yaw() + a[4] * MAX_YAW_STEP, -YAW_LIM, YAW_LIM))
        self.roll_cmd = float(np.clip(self.tool_roll() + a[5] * MAX_ROLL_STEP, -ROLL_LIM, ROLL_LIM))
        self.rot_des = _Rz(self.yaw_cmd) @ self.rot_base @ _Rx(self.roll_cmd)
        self.tcp_cmd = np.clip(self.tcp_cmd + a[:3] * MAX_STEP, WS_LOW, WS_HIGH)
        self.q_cmd = self._solve_ik(self.tcp_cmd, self.q_cmd)
        self.g_cmd = GRIP_CLOSE if a[3] > 0 else GRIP_OPEN
        self.data.ctrl[:6], self.data.ctrl[6] = self.q_cmd, self.g_cmd
        for _ in range(SUBSTEPS):
            self.data.qfrc_applied[self.arm_dof] = self.data.qfrc_bias[self.arm_dof]  # 중력 보상 (처짐 방지)
            mujoco.mj_step(self.model, self.data)
        self.t += 1
        self._grasp = self.grasped()
        site = self.site()
        placed = self.placed()
        reward = self._reward(a, site, placed)
        dropped = site[2] < min(0.004, self.hz[self.target] + self.hole_z[self.target] - 0.012) or np.linalg.norm(site[:2] - np.array([0.46, -0.29])) > 0.6
        terminated = bool(placed or dropped)
        truncated = self.t >= self.max_steps
        info = {"is_success": bool(placed), "grasped": self._grasp, "target": self.target,
                "dropped": bool(dropped), "n_stacked": len(self.stack)}
        self._update_track(site)
        if terminated or truncated:
            info.update(self._episode_diag(site, placed, dropped))
        if self.on_step is not None:
            self.on_step()
        return self._obs_vec(), float(reward) * REWARD_SCALE, terminated, truncated, info

    # ---------- 에피소드 진단 (로그용, 학습·보상에는 쓰지 않는다) ----------
    def _reset_track(self):
        self._ever_grasp, self._max_lift, self._min_dxy, self._grasp_steps = False, 0.0, 9.9, 0

    def _update_track(self, site):
        self._ever_grasp |= bool(self._grasp)
        self._grasp_steps += int(self._grasp)
        if self._grasp:
            self._max_lift = max(self._max_lift, float(site[2] - self._z0))
            self._min_dxy = min(self._min_dxy, float(np.linalg.norm(site[:2] - self.skewer_xy)))

    def _episode_diag(self, site, placed, dropped):
        """에피소드가 끝났을 때 실패 단계와 오차값을 info 로 돌려준다. 단계: 성공 / 못 집음 / 들다 놓침 / 꼬챙이 못 맞춤 / 꽂기 실패 / 시간초과."""
        dxy = float(np.linalg.norm(site[:2] - self.skewer_xy))
        clear = ROD_TOP_Z + self.hz[self.target] + 0.03
        if placed:
            stage = "success"
        elif not self._ever_grasp:
            stage = "no_grasp"
        elif self._max_lift < 0.5 * (clear - self._z0):
            stage = "lift_fail"
        elif self._min_dxy > 0.008:
            stage = "align_fail"
        else:
            stage = "insert_fail"
        reason = "success" if placed else ("dropped" if dropped else "timeout")
        return {"stage": stage, "end_reason": reason, "steps": int(self.t),
                "lying": int(bool(self.lying.get(self.target, 0))),
                "perc_pos_err": float(np.linalg.norm(self.perc_err)), "perc_yaw_err": float(abs(self.perc_yaw)),
                "perc_after_grasp": int(self.perc_err_after_grasp), "min_dxy": float(self._min_dxy),
                "final_dxy": dxy, "max_lift": float(self._max_lift), "grasp_steps": int(self._grasp_steps),
                "n_stacked": len(self.stack)}

    def placed(self):
        """놓은 모형이 꼬챙이 축 위(4mm 이내)에서 쌓임 위에 앉아(rest_z ±8mm) 멈췄는가. 손에 쥔 채로는 성공이 아니다."""
        s = self.site()
        v = np.linalg.norm(self.data.qvel[self.free_dof[self.target]:self.free_dof[self.target] + 3])
        return bool(not self._grasp and self.g_cmd == GRIP_OPEN and np.linalg.norm(s[:2] - self.skewer_xy) < 0.004
                    and abs(s[2] - self.rest_z()) < 0.008 and v < 0.03)

    def _reward(self, a, site, placed):
        tcp = self.tcp()
        rz = self.rest_z()
        clear = ROD_TOP_Z + self.hz[self.target] + 0.03        # 구멍이 막대 끝 위로 3cm 이상 올라온 높이
        r = 1 - np.tanh(10 * np.linalg.norm(tcp - site))                   # 접근 (0~1)
        if not self._grasp:
            r += 0.5 * (1 - np.tanh(3 * abs(self.yaw_error())))             # 그리퍼를 모형 방향에 맞추기
        dxy = np.linalg.norm(site[:2] - self.skewer_xy)
        if self._grasp:
            r += 1.0                                                        # 파지
            r += 2.0 * np.clip((site[2] - self._z0) / max(clear - self._z0, 1e-3), 0, 1)   # 들어올리기
            r += 2.0 * (1 - np.tanh(8 * dxy))                               # 꼬챙이 위로 운반
        if dxy < 0.008:                                                     # 정렬되면 삽입 깊이 보상 (쌓임 위 안착 높이까지)
            r += 5.0 * np.clip((clear - site[2]) / (clear - rz), 0, 1)
        if placed:
            # 성공하면 에피소드가 끝나므로, 남은 스텝에서 받을 수 있던 보상(스텝당 최대 약 12)보다 항상 크게 줘야
            # 정책이 보상을 더 받으려고 성공을 미루지 않는다.
            r += 50.0 + 12.0 * (self.max_steps - self.t)
        return r - 0.01 * float(np.sum(a ** 2))

    # ---------- 여러 개를 이어서 꿰기 (카드 한 장 = 꼬챙이 2줄, 5개씩) ----------
    def advance(self, target, skewer=None):
        """방금 꿴 모형을 꽂힌 목록에 넣고, 물리 상태는 그대로 둔 채 다음 목표로 넘어간다. 먼저 retreat() 로 팔을 빼 둘 것.
        skewer: 다음 모형을 꿸 꼬챙이 번호 (None 이면 같은 꼬챙이)."""
        self.tops[self.skewer] += 2 * self.hz[self.target]
        self.stack.append(self.target)
        if skewer is not None:
            self.skewer = int(skewer)
        assert all(target not in st for st in self.stacks) and target != self.target and len(self.stack) < MAX_STACK
        self.target = target
        self.t, self._grasp, self._z0 = 0, False, self.site()[2]
        self._reset_track()
        return self._obs_vec()

    def restart_attempt(self):
        """같은 목표 과일을 다시 시도한다 (실패 후 retreat() 로 팔을 빼 둔 뒤). 과일이 지금 놓인 자세 그대로 다시 집는다. 새 관측을 돌려준다."""
        n = self.target
        self.lying[n] = int(abs(self.data.xmat[self.body_id[n]].reshape(3, 3)[2, 2]) < 0.7) * (self.lying.get(n, 0) or 1)   # 떨어뜨렸다면 지금 자세로 다시 판단
        self.t, self._grasp, self._z0 = 0, False, self.site()[2]
        self._reset_track()
        return self._obs_vec()

    def on_rod_correctly(self, name=None):
        """목표 과일이 꼬챙이 축 위에 꿰어져 쌓임 위에 앉아 있는가 (재시도 필요 여부 판단)."""
        s = self.site(name)
        return bool(np.linalg.norm(s[:2] - self.skewer_xy) < 0.006 and abs(s[2] - self.rest_z(name)) < 0.012)

    def retreat(self):
        """그리퍼를 연 채로 위로 올라가 꼬챙이에서 벗어나 시작 자세(READY_TCP)로 돌아간다 (스크립트 동작). 굴렸던 손목도 되돌린다. 쓴 스텝 수를 돌려준다."""
        n, go = 0, lambda tgt, cur: np.clip(0.6 * (tgt - cur) / MAX_STEP, -1, 1)
        for phase in range(4):
            for _ in range(80):
                tcp = self.tcp()
                roll_back = float(np.clip(0.8 * (0.0 - self.tool_roll()) / MAX_ROLL_STEP, -1, 1))
                if phase == 0:                            # 막대 끝 위로 올라간다 (굴린 채)
                    goal, done, rb = np.array([tcp[0], tcp[1], ROD_TOP_Z + 0.12]), tcp[2] > ROD_TOP_Z + 0.10, 0.0
                elif phase == 1:                          # 높은 곳에서 손목을 되돌린다
                    goal, done, rb = np.array([tcp[0], tcp[1], ROD_TOP_Z + 0.12]), abs(self.tool_roll()) < 0.05, roll_back
                elif phase == 2:
                    goal, done, rb = np.array([READY_TCP[0], READY_TCP[1], ROD_TOP_Z + 0.12]), np.linalg.norm(tcp[:2] - READY_TCP[:2]) < 0.01, roll_back
                else:
                    goal, done, rb = READY_TCP.copy(), abs(tcp[2] - READY_TCP[2]) < 0.01, roll_back
                if done:
                    break
                self.step(np.array([*go(goal, tcp), -1.0, 0.0, rb]))
                n += 1
        return n

    def render(self):
        if self._renderer is None:
            self._renderer = mujoco.Renderer(self.model, 480, 640)
        cam = mujoco.MjvCamera()
        cam.lookat[:], cam.distance, cam.azimuth, cam.elevation = (0.45, -0.1, 0.1), 1.0, 135, -30
        self._renderer.update_scene(self.data, cam)
        return self._renderer.render()


# ---------- 점검용 스크립트 전문가 ----------
ROLL_XY = np.array([0.40, -0.12])       # 쓰러진 과일을 들고 손목을 굴리는 자리 (꼬챙이 옆. 작업 영역 가장자리에서는 팔이 굴림을 못 따라온다)
ROLL_YAW = np.pi / 2                    # 굴린 뒤 도구 방향: 수평으로 +y (접선 방향). 반경 방향(+x)이면 손목이 베이스에 너무 붙어 팔이 못 닿는다


def expert_action(env, phase=None):
    """상태(관측으로 알 수 있는 값)만으로 행동을 정하는 규칙 정책. 내부 기억(단계)이 없어서
    같은 관측이면 항상 같은 행동 → 모방학습(BC)으로 배우기 쉽다. phase 인자는 호환용이라 쓰지 않는다.
    서 있는 과일: 도구를 아래로 한 채 집고 꿴다. 쓰러진 과일: 위에서 집어 올린 뒤 손목을 90도 굴려(도구가 수평) 구멍을 수직으로 만들고 꿴다."""
    tcp, site = env.tcp(), env.perceived_site()          # 카메라가 알려준 위치 기준 (오차가 없으면 실제와 같다)
    go = lambda tgt, cur: np.clip(0.6 * (tgt - cur) / MAX_STEP, -1, 1)   # 이득 0.6: 추종 지연으로 진동하지 않게
    err = env.skewer_xy - site[:2]
    dxy = np.linalg.norm(err)
    roll, yaw = env.tool_roll(), env.tool_yaw()
    lying = env.is_lying()
    roll_back = float(np.clip(0.8 * (0.0 - roll) / MAX_ROLL_STEP, -1, 1))     # 손목을 원래(도구가 아래)로 되돌리는 행동
    if not env._grasp:
        if dxy < 0.012 and site[2] < (RELEASE_Z + 0.02 if abs(roll) < 0.3 else ROD_TOP_Z + 0.02):   # ---- 이미 꼬챙이에 꿰어 놓은 뒤: 연 채로 위로 빠진다 ----
            if abs(roll) > 0.05:                         # 굴린 채면 먼저 막대 끝 위로 충분히 올라간 뒤에 되돌린다 (손가락이 과일 위를 쓸지 않게)
                return np.array([0, 0, 0.5, -1.0, 0, roll_back if tcp[2] > ROD_TOP_Z + 0.10 else 0.0], np.float32)
            return np.array([0, 0, 0.5, -1.0, 0, 0], np.float32)
        dxy_t = np.linalg.norm(site[:2] - tcp[:2])       # ---- 집기 ----
        grasp_z = site[2] + (LIE_GRASP_DZ if lying else 0.006)
        yerr = env.yaw_error()                           # 그리퍼를 모형의 얇은 쪽에 맞춰 돌려야 함
        turn = float(np.clip(0.8 * yerr / MAX_YAW_STEP, -1, 1))
        aligned = abs(yerr) < 0.12                       # 약 7도 이내
        near = dxy_t < 0.006 and abs(tcp[2] - grasp_z) < 0.008 and aligned and abs(roll) < 0.1
        if near:                                         # 자리를 잡았으면 가만히 닫는다
            return np.array([0, 0, 0, 1.0, 0, 0], np.float32)
        funnel = np.clip((dxy_t - 0.006) / 0.02, 0, 1) if aligned else 1.0   # xy·방향이 맞을수록 깔때기처럼 내려감
        hover = grasp_z + 0.10 * funnel
        return np.array([*go(np.array([site[0], site[1], hover]), tcp), -1.0, turn, roll_back], np.float32)
    # ---- 집은 뒤 ----
    if lying and roll < ROLL_GOAL - 0.2:                 # 쓰러진 과일: 들어 올려 꼬챙이 옆으로 옮기고 손목을 굴려 구멍을 수직으로 만든다
        if site[2] < Z_ROLL - 0.015 and roll < 0.3:      # 1) 먼저 충분히 들어 올림
            lift = go(np.array([0, 0, Z_ROLL]), np.array([0, 0, site[2]]))[2]
            return np.array([0, 0, lift, 1.0, 0, 0], np.float32)
        far = np.linalg.norm(site[:2] - ROLL_XY)
        if far > 0.015 and roll < 0.3:                   # 2) 굴리는 자리로 옮김 (높이 유지)
            mv = go(np.array([*ROLL_XY, Z_ROLL]), np.array([*site[:2], site[2]]))
            return np.array([*mv, 1.0, 0, 0], np.float32)
        hold = go(np.array([*ROLL_XY, Z_ROLL]), np.array([*site[:2], site[2]]))   # 3) 제자리에서 굴리고 방향을 돌림
        turn = float(np.clip(0.8 * (ROLL_YAW - yaw) / MAX_YAW_STEP, -1, 1))
        rl = float(np.clip(0.8 * (ROLL_GOAL - roll) / MAX_ROLL_STEP, -1, 1))
        return np.array([*hold, 1.0, turn, rl], np.float32)
    if lying:                                            # 굴린 뒤: 구멍이 수직. 도구가 수평이라 판이 막대 끝에 닿지 않으므로 끝까지 내려 놓는다
        rz = env.rest_z()
        bottom = site[2] - env.hole_z[env.target] * env.hole_sign() - env.hz[env.target]          # 과일 아랫면 높이
        depth = ROD_TOP_Z - bottom                                              # 막대 끝이 구멍 안으로 들어간 깊이
        if dxy < 0.004 and (depth >= LIE_RELEASE_DEPTH or site[2] <= rz + 0.003):   # 막대가 충분히 들어갔으면 놓는다 (끝까지 쥔 채 누르면 어긋남에 끼므로, 서 있는 과일처럼 중력으로 내려앉게 함)
            return np.array([*np.clip(err / MAX_STEP, -1, 1), 0.0, -1.0, 0.0, 0.0], np.float32)
        top = ROD_TOP_Z + env.hz[env.target] + 0.02      # 구멍이 막대 끝 위로 올라온 높이
        if dxy < 0.006 or (site[2] < top + 0.015 and dxy < 0.012):
            slow = site[2] < top + 0.03
            act = np.array([*np.clip(err / MAX_STEP, -1, 1), (-0.25 if slow else -0.5) if dxy < 0.002 else 0.0])
        else:
            xy_gain = np.clip((site[2] - top) / 0.04, 0, 1)
            lift = go(np.array([0, 0, Z_ROLL]), np.array([0, 0, site[2]]))[2:3]
            act = np.array([*(np.clip(err / MAX_STEP, -1, 1) * xy_gain), *lift])
        return np.array([*act, 1.0, float(np.clip(0.8 * (ROLL_YAW - yaw) / MAX_YAW_STEP, -1, 1)),
                         float(np.clip(0.8 * (ROLL_GOAL - roll) / MAX_ROLL_STEP, -1, 1))], np.float32)
    # 서 있는 과일: 운반 · 꿰기 · 놓기 (도구는 아래)
    if dxy < 0.004 and site[2] <= max(RELEASE_Z, env.rest_z() + 0.003):   # 충분히 내려왔거나 쌓임에 닿았고 정렬됐으면 놓는다 (이후엔 막대를 따라 내려앉음)
        return np.array([*np.clip(err / MAX_STEP, -1, 1), 0.0, -1.0, 0.0, roll_back], np.float32)
    if dxy < 0.006 or (site[2] < ROD_TOP_Z + 0.015 and dxy < 0.012):
        slow = site[2] < ROD_TOP_Z + 0.04                 # 막대 끝이 구멍에 들어가는 구간은 천천히 (미끄러짐/끼임 방지)
        act = np.array([*np.clip(err / MAX_STEP, -1, 1), (-0.25 if slow else -0.5) if dxy < 0.002 else 0.0])
    else:
        xy_gain = np.clip((tcp[2] - (ROD_TOP_Z + 0.02)) / 0.04, 0, 1)   # 충분히 올라간 뒤에만 옆으로 이동
        lift = go(np.array([0, 0, ROD_TOP_Z + 0.12]), np.array([0, 0, tcp[2]]))[2:3]
        act = np.array([*(np.clip(err / MAX_STEP, -1, 1) * xy_gain), *lift])
    return np.array([*act, 1.0, 0.0, roll_back], np.float32)


if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 10
    env = FR5SkewerEnv()
    wins = 0
    for ep in range(n):
        obs, info = env.reset(seed=ep)
        ret = 0.0
        for _ in range(env.max_steps):
            obs, r, term, trunc, info = env.step(expert_action(env))
            ret += r
            if term or trunc:
                break
        wins += info["is_success"]
        print(f"ep{ep} 꽂힘 {len(env.stack)}개 {info['target']:16s} 성공 {info['is_success']} 스텝 {env.t} 보상 {ret:.1f}")
    print(f"전문가 성공률 {wins}/{n}")
