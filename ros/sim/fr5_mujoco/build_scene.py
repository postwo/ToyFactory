import re

# ===== 여기만 고치면 됨 =====
# (이름, 모양, 색상 rgba, 바닥 위치 x, y)
PIECES = [
    ("strawberry", "sphere",   "0.85 0.2 0.25 1",  0.30, -0.25),
    ("blueberry",  "sphere",   "0.45 0.7 0.9 1",   0.38, -0.25),
    ("cracker",    "box",      "0.95 0.95 0.95 1", 0.46, -0.25),
    ("lemon",      "cylinder", "0.98 0.92 0.5 1",  0.54, -0.25),
]
SKEWER_POS = (0.40, 0.0)      # 꼬챙이 받침대 위치 x, y
ARM_HOME = "0 -1.57 1.57 -1.57 -1.57 0"
# ============================

A = 0.015      # 모형 반폭 (3cm)
H = 0.0055     # 구멍 반폭 (11mm)
HZ = 0.0125    # 모형 반높이 (2.5cm)
W = (A - H) / 2
O = H + W

def piece_xml(name, shape, rgba, x, y):
    if shape == "sphere":
        vis = f'<geom type="sphere" size="0.016" rgba="{rgba}" contype="0" conaffinity="0" group="1" density="0"/>'
    elif shape == "box":
        vis = f'<geom type="box" size="{A} {A} {HZ}" rgba="{rgba}" contype="0" conaffinity="0" group="1" density="0"/>'
    else:
        vis = f'<geom type="cylinder" size="0.016 {HZ}" rgba="{rgba}" contype="0" conaffinity="0" group="1" density="0"/>'
    col = f'group="3" density="600" friction="1 0.01 0.001"'
    return f'''
    <body name="{name}" pos="{x} {y} {HZ}">
      <freejoint name="{name}_joint"/>
      {vis}
      <geom type="box" size="{W} {A} {HZ}" pos="{-O} 0 0" {col}/>
      <geom type="box" size="{W} {A} {HZ}" pos="{O} 0 0" {col}/>
      <geom type="box" size="{H} {W} {HZ}" pos="0 {-O} 0" {col}/>
      <geom type="box" size="{H} {W} {HZ}" pos="0 {O} 0" {col}/>
      <site name="{name}_site" size="0.003" rgba="0 1 0 1"/>
    </body>'''

sx, sy = SKEWER_POS
skewer = f'''
    <body name="skewer_stand" pos="{sx} {sy} 0">
      <geom name="stand_base" type="box" size="0.05 0.05 0.01" pos="0 0 0.01" rgba="0.4 0.4 0.42 1"/>
      <geom name="skewer_handle" type="cylinder" size="0.01 0.03" pos="0 0 0.05" rgba="0.87 0.75 0.58 1"/>
      <geom name="skewer_rod" type="cylinder" size="0.004 0.06" pos="0 0 0.14" rgba="0.87 0.75 0.58 1" friction="0.3 0.01 0.001"/>
      <site name="skewer_base" pos="0 0 0.08" size="0.004" rgba="0 0 1 1"/>
      <site name="skewer_tip" pos="0 0 0.20" size="0.004" rgba="1 0 0 1"/>
    </body>'''

objects = "<mujoco>\n  <worldbody>" + skewer + "".join(piece_xml(*p) for p in PIECES) + "\n  </worldbody>\n</mujoco>\n"
open("objects.xml", "w").write(objects)

# scene.xml에 objects.xml 포함 + keyframe 갱신
s = open("scene.xml").read()
if 'objects.xml' not in s:
    s = s.replace('<include file="fr5_gripper.xml"/>',
                  '<include file="fr5_gripper.xml"/>\n  <include file="objects.xml"/>')
piece_q = " ".join(f"{x} {y} {HZ} 1 0 0 0" for _, _, _, x, y in PIECES)
key = (f'<keyframe>\n    <key name="home"\n'
       f'         qpos="{ARM_HOME} 0 0 {piece_q}"\n'
       f'         ctrl="{ARM_HOME} 0"/>\n  </keyframe>')
s = re.sub(r'<keyframe>.*?</keyframe>', key, s, flags=re.S)
open("scene.xml", "w").write(s)
print("objects.xml 생성, scene.xml 갱신 완료")
