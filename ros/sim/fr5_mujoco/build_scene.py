import json
import os
import re

# ===== 여기만 고치면 됨 =====
# (이름, 바닥 위치 x, y) — 모양·무늬는 make_pieces.py 가 사진에서 만든 meshes/pieces/<이름>.obj 와
# textures/<이름>.png 를 쓴다. (사진을 바꿨다면 먼저 python3 make_pieces.py 실행)
PIECES = [
    # 1열
    ("starfruit",       0.30, -0.25),
    ("blueberry",       0.38, -0.25),
    ("pineapple",       0.46, -0.25),
    ("strawberry",      0.54, -0.25),
    ("lemon",           0.62, -0.25),
    # 2열
    ("grape",           0.30, -0.33),
    ("pink_strawberry", 0.38, -0.33),
    ("kiwi",            0.46, -0.33),
    ("cracker",         0.54, -0.33),
    ("orange",          0.62, -0.33),
]
# 꼬챙이 받침대. 실물은 하나만 설치한다 (카드를 반으로 잘라 한 줄씩 보여 준다). fr5_env.py 의 SKEWERS 와 같아야 함
SKEWERS = [(0.40, 0.0)]
# 꼬챙이 치수 (과일 5개 높이 합 최대 약 17cm → 막대는 손잡이 위로 20cm, 여유 3cm)
HANDLE_R, HANDLE_HALF_LEN = 0.010, 0.010     # 손잡이 지름 2cm, 길이 2cm (추정)
ROD_R, ROD_LEN = 0.005, 0.196                # 막대 지름 10mm (구멍 12mm, 실측), 바닥에서 끝까지 236mm (실측)
ARM_HOME = "0 -1.57 1.57 -1.57 -1.57 0"
# ============================

HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)
H = 0.006      # 구멍 반폭 (12mm, 실측) — make_pieces.py 와 같아야 함
INFO = json.load(open("pieces_info.json"))


def mesh_asset(name):
    return f'''
    <mesh name="{name}_mesh" file="pieces/{name}.obj"/>
    <texture name="{name}_tex" type="2d" file="textures/{name}.png"/>
    <material name="{name}_mat" texture="{name}_tex" rgba="1 1 1 1" specular="0.15" shininess="0.2"/>'''


def piece_xml(name, x, y):
    i = INFO[name]
    hz, t = i["half_h"], i["half_t"]
    hx = i["hole_x"]
    vis = f'<geom type="mesh" mesh="{name}_mesh" material="{name}_mat" contype="0" conaffinity="0" group="1" density="0"/>'

    # 충돌: 가운데 구멍(2H)이 뚫린 사각 링 (구멍 위치 기준). 구멍 옆 폭은 실제 모양에 맞춤
    left, right = min(i["ring_left"], 0.016) - 0.0005, min(i["ring_right"], 0.016) - 0.0005
    wl, wr, wy = (left - H) / 2, (right - H) / 2, (t - H) / 2
    col = 'group="3" density="600" friction="1 0.01 0.001" solref="0.005 1"'
    return f'''
    <body name="{name}" pos="{x} {y} {hz:.5f}">
      <freejoint name="{name}_joint"/>
      {vis}
      <geom type="box" size="{wl:.5f} {t:.5f} {hz:.5f}" pos="{hx - H - wl:.5f} 0 0" {col}/>
      <geom type="box" size="{wr:.5f} {t:.5f} {hz:.5f}" pos="{hx + H + wr:.5f} 0 0" {col}/>
      <geom type="box" size="{H} {wy:.5f} {hz:.5f}" pos="{hx:.5f} {-(H + wy):.5f} 0" {col}/>
      <geom type="box" size="{H} {wy:.5f} {hz:.5f}" pos="{hx:.5f} {H + wy:.5f} 0" {col}/>
      <site name="{name}_site" pos="{hx:.5f} 0 {i["hole_z"]:.5f}" size="0.003" rgba="0 1 0 1"/>
    </body>'''


def skewer_xml(k, sx, sy):
    base = 2 * HANDLE_HALF_LEN + 0.02          # 손잡이 윗면 높이 = 막대 시작 (0.04)
    return f'''
    <body name="skewer_stand{k}" pos="{sx} {sy} 0">
      <geom name="stand_base{k}" type="box" size="0.05 0.05 0.01" pos="0 0 0.01" rgba="0.4 0.4 0.42 1"/>
      <geom name="skewer_handle{k}" type="cylinder" size="{HANDLE_R} {HANDLE_HALF_LEN}" pos="0 0 {0.02 + HANDLE_HALF_LEN:.4f}" rgba="0.87 0.75 0.58 1"/>
      <geom name="skewer_rod{k}" type="cylinder" size="{ROD_R} {ROD_LEN / 2}" pos="0 0 {base + ROD_LEN / 2:.4f}" rgba="0.87 0.75 0.58 1" friction="0.1 0.005 0.0001" priority="1"/>
      <site name="skewer_base{k}" pos="0 0 {base:.4f}" size="0.004" rgba="0 0 1 1"/>
      <site name="skewer_tip{k}" pos="0 0 {base + ROD_LEN:.4f}" size="0.004" rgba="1 0 0 1"/>
    </body>'''


skewer = "".join(skewer_xml(k, *p) for k, p in enumerate(SKEWERS))

meshes = "".join(mesh_asset(p[0]) for p in PIECES)
asset = f"\n  <asset>{meshes}\n  </asset>" if meshes else ""
objects = ("<mujoco>" + asset + "\n  <worldbody>" + skewer
           + "".join(piece_xml(*p) for p in PIECES) + "\n  </worldbody>\n</mujoco>\n")
open("objects.xml", "w").write(objects)

# scene.xml에 objects.xml 포함 + keyframe 갱신
s = open("scene.xml").read()
if 'objects.xml' not in s:
    s = s.replace('<include file="fr5_gripper.xml"/>',
                  '<include file="fr5_gripper.xml"/>\n  <include file="objects.xml"/>')
piece_q = " ".join(f"{x} {y} {INFO[n]['half_h']:.5f} 1 0 0 0" for n, x, y in PIECES)
key = (f'<keyframe>\n    <key name="home"\n'
       f'         qpos="{ARM_HOME} 0 0 {piece_q}"\n'
       f'         ctrl="{ARM_HOME} 0"/>\n  </keyframe>')
s = re.sub(r'<keyframe>.*?</keyframe>', key, s, flags=re.S)
open("scene.xml", "w").write(s)
print("objects.xml 생성, scene.xml 갱신 완료")
