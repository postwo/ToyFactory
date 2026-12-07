import json
import math
import os
import re

from layout import load_layout

CELL = load_layout()                         # 배치 값은 layout.yaml

# ===== 여기만 고치면 됨 =====
# (이름, 바닥 위치 x, y) — 모양·무늬는 make_pieces.py 가 사진에서 만든 meshes/pieces/<이름>.obj 와
# textures/<이름>.png 를 쓴다. (사진을 바꿨다면 먼저 python3 make_pieces.py 실행)
PIECES = [
    # 1열
    ("starfruit",       0.285, -0.22),
    ("blueberry",       0.3475, -0.22),
    ("pineapple",       0.41, -0.22),
    ("strawberry",      0.4725, -0.22),
    ("lemon",           0.535, -0.22),
    # 2열
    ("grape",           0.285, -0.3),
    ("pink_strawberry", 0.3475, -0.3),
    ("kiwi",            0.41, -0.3),
    ("cracker",         0.4725, -0.3),
    ("orange",          0.535, -0.3),
]
# 꼬챙이 받침대 2개 (layout.yaml 의 skewers)
SKEWERS = [tuple(p) for p in CELL["skewers"]]
# 꼬챙이 치수 (과일 5개 높이 합 최대 약 17cm → 막대는 손잡이 위로 20cm, 여유 3cm)
HANDLE_R, HANDLE_HALF_LEN = 0.010, 0.033     # 손잡이 길이 6.6cm (실측), 지름 2cm (사진 비율 추정). 받침 판 없이 탁자에 바로 선다
ROD_R, ROD_LEN = 0.005, 0.169                # 막대 지름 10mm (구멍 12mm, 실측), 손잡이 위 16.9cm (실측)
# 골판지 판과 흰 틀 (작업 장면에는 넣지 않고 export_tray.py 의 공용 모형에만 쓴다). 골판지 34 x 27.5cm (실측), 가로를 x 방향으로 둔다. 로봇 기준 위치와 틀 높이·두께는 추정. 중심은 fr5_env.py 의 LAYOUT_X/Y 중심과 같아야 함
BOARD_CENTER, BOARD_W, BOARD_D = (0.41, -0.26), 0.34, 0.275
WALL_H, WALL_T = 0.030, 0.005
# 키트박스 (폼보드, 칸 5개 한 줄). 긴 변이 x 방향, 초록 끝이 -x, 빨간 끝이 +x.
# 칸 길이는 손그림 값, 벽 높이는 실측(바닥판 포함). 칸 폭·판 두께·로봇 기준 위치와 칸막이 높이(옆벽과 같게)는 추정
KIT_CENTER = tuple(CELL["kit_center"])
KIT_YAW = CELL["kit_yaw"]                           # 키트박스 긴 변이 y 방향
KIT_Z = CELL["kit_z"]                               # 키트박스 바닥판 밑면 = LIMO 적재면
# LIMO: 앞이 +x 를 향해 정차. 키트박스는 차체를 가로질러, 가운데 평평한 구간(앞뒤 중심에서 2cm 뒤)에 놓는다. 로봇 기준 위치·방향은 추정
LIMO_KIT_OFFSET = -0.02
LIMO_YAW = CELL["limo_yaw"]
LIMO_POS = (KIT_CENTER[0] - LIMO_KIT_OFFSET * math.cos(LIMO_YAW), KIT_CENTER[1] - LIMO_KIT_OFFSET * math.sin(LIMO_YAW))
KIT_CELLS = (0.034, 0.040, 0.040, 0.041, 0.040)     # 초록 끝부터
KIT_W, KIT_T, KIT_WALL_H = 0.040, CELL["kit_t"], 0.016
KIT_END_H_GREEN, KIT_END_H_RED = 0.050, 0.046
KIT_FLOOR = 0.005                                   # 바닥판 두께: 칸 안의 과일은 이만큼 높이 놓인다


def kit_cell_offsets():
    """칸 5개 중심의 키트박스 긴 변 방향 위치. 초록 끝부터."""
    x = -(sum(KIT_CELLS) + KIT_T * (len(KIT_CELLS) - 1)) / 2
    out = []
    for w in KIT_CELLS:
        out.append(x + w / 2)
        x += w + KIT_T
    return out


def kit_cell_centers():
    """칸 5개의 장면 좌표 (x, y). 초록 끝부터."""
    return [(KIT_CENTER[0] + u * math.cos(KIT_YAW), KIT_CENTER[1] + u * math.sin(KIT_YAW)) for u in kit_cell_offsets()]


ARM_HOME = "0 -1.57 1.57 -1.57 -1.57 0"
# ============================

HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)
H = 0.006      # 구멍 반지름 (지름 12mm, 실측) — make_pieces.py 와 같아야 함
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

    # 충돌: 가운데 구멍이 뚫린 링 (구멍 위치 기준). 사각 구멍의 네 모서리를 비스듬한 조각으로 메워 원(지름 2H)에 외접하는 팔각형으로 만든다. 구멍 옆 폭은 실제 모양에 맞춤
    left, right = min(i["ring_left"], 0.016) - 0.0005, min(i["ring_right"], 0.016) - 0.0005
    wl, wr, wy = (left - H) / 2, (right - H) / 2, (t - H) / 2
    col = 'group="3" density="600" friction="1 0.01 0.001" solref="0.005 1"'
    side, cw = H * 0.41421356, 0.0012          # 팔각형 한 변의 절반, 모서리 조각의 반두께
    corners = "".join(
        f'\n      <geom type="box" size="{cw} {side:.5f} {hz:.5f}" pos="{hx + (H + cw) * math.cos(a):.5f} {(H + cw) * math.sin(a):.5f} 0" euler="0 0 {a:.5f}" {col}/>'
        for a in (math.pi / 4, 3 * math.pi / 4, -3 * math.pi / 4, -math.pi / 4))
    return f'''
    <body name="{name}" pos="{x} {y} {hz:.5f}">
      <freejoint name="{name}_joint"/>
      {vis}
      <geom type="box" size="{wl:.5f} {t:.5f} {hz:.5f}" pos="{hx - H - wl:.5f} 0 0" {col}/>
      <geom type="box" size="{wr:.5f} {t:.5f} {hz:.5f}" pos="{hx + H + wr:.5f} 0 0" {col}/>
      <geom type="box" size="{H} {wy:.5f} {hz:.5f}" pos="{hx:.5f} {-(H + wy):.5f} 0" {col}/>
      <geom type="box" size="{H} {wy:.5f} {hz:.5f}" pos="{hx:.5f} {H + wy:.5f} 0" {col}/>{corners}
      <site name="{name}_site" pos="{hx:.5f} 0 {i["hole_z"]:.5f}" size="0.003" rgba="0 1 0 1"/>
    </body>'''


def skewer_xml(k, sx, sy):
    base = 2 * HANDLE_HALF_LEN                 # 손잡이 윗면 높이 = 막대 시작
    return f'''
    <body name="skewer_stand{k}" pos="{sx} {sy} 0">
      <geom name="skewer_handle{k}" type="cylinder" size="{HANDLE_R} {HANDLE_HALF_LEN}" pos="0 0 {HANDLE_HALF_LEN:.4f}" rgba="0.87 0.75 0.58 1"/>
      <geom name="skewer_rod{k}" type="cylinder" size="{ROD_R} {ROD_LEN / 2}" pos="0 0 {base + ROD_LEN / 2:.4f}" rgba="0.87 0.75 0.58 1" friction="0.1 0.005 0.0001" priority="1"/>
      <site name="skewer_base{k}" pos="0 0 {base:.4f}" size="0.004" rgba="0 0 1 1"/>
      <site name="skewer_tip{k}" pos="0 0 {base + ROD_LEN:.4f}" size="0.004" rgba="1 0 0 1"/>
    </body>'''


def kit_xml():
    cx, cy, t = 0.0, 0.0, KIT_T                     # 아래 좌표는 키트박스 몸체 기준
    cells, centers = KIT_CELLS, kit_cell_offsets()
    half_len = (sum(cells) + t * (len(cells) - 1)) / 2
    parts = []                                      # (이름, x, y, 반폭 x, 반폭 y, 높이, 색)
    white = "0.93 0.92 0.95 1"
    for side, sign in (("front", -1), ("back", 1)):
        parts.append((f"kit_{side}", cx, cy + sign * (KIT_W + t) / 2, half_len + t, t / 2, KIT_WALL_H, white))
    for k in range(len(cells) - 1):
        parts.append((f"kit_div{k}", centers[k] + cells[k] / 2 + t / 2, cy, t / 2, KIT_W / 2, KIT_WALL_H, white))
    for name, sign, end_h, color in (("kit_end_green", -1, KIT_END_H_GREEN, "0.1 0.55 0.35 1"), ("kit_end_red", 1, KIT_END_H_RED, "0.85 0.12 0.15 1")):
        x = cx + sign * (half_len + t / 2)
        parts.append((name, x, cy, t / 2, KIT_W / 2 + t, end_h - 0.004, white))
        parts.append((name + "_tape", x, cy, t / 2, KIT_W / 2 + t, 0.004, color))      # 맨 위 4mm 는 색 테이프 (벽 높이에 포함)
    out = f'''
    <body name="kit" pos="{KIT_CENTER[0]} {KIT_CENTER[1]} {KIT_Z}" euler="0 0 {KIT_YAW:.6f}">
    <geom name="kit_floor" type="box" size="{half_len + t:.5f} {KIT_W / 2 + t:.5f} {KIT_FLOOR / 2}" pos="0 0 {KIT_FLOOR / 2}" rgba="{white}"/>'''
    for name, x, y, sx, sy, h, color in parts:
        z = (KIT_END_H_GREEN if "green" in name else KIT_END_H_RED) - h / 2 if name.endswith("_tape") else h / 2
        out += f'''
    <geom name="{name}" type="box" size="{sx:.5f} {sy:.5f} {h / 2:.5f}" pos="{x:.5f} {y:.5f} {z:.5f}" rgba="{color}"/>'''
    return out + "\n    </body>"


LIMO = json.load(open("limo_parts.json"))          # make_limo.py 가 만든 메쉬 목록


def limo_assets():
    return "".join(f'\n    <mesh name="{p["file"][:-4]}" file="limo/{p["file"]}"/>' for v in LIMO.values() for p in v)


def limo_xml():
    vis = 'type="mesh" contype="0" conaffinity="0" group="1" density="0"'
    col = 'group="3" rgba="0.2 0.2 0.2 1"'
    out = f'\n    <body name="limo" pos="{LIMO_POS[0]} {LIMO_POS[1]:.4f} 0" euler="0 0 {LIMO_YAW:.6f}">'
    for p in LIMO["limo_base"]:                     # 원본 메쉬는 왼쪽이 앞이라 90도 돌림
        out += f'\n      <geom {vis} mesh="{p["file"][:-4]}" euler="0 0 {math.pi / 2:.6f}" rgba="{" ".join(map(str, p["rgb"]))} 1"/>'
    for x in (0.1, -0.1):
        for y in (0.07, -0.07):
            roll = 0 if y > 0 else math.pi
            for p in LIMO["limo_wheel"]:
                out += f'\n      <geom {vis} mesh="{p["file"][:-4]}" pos="{x} {y} 0.045" euler="{roll:.6f} 0 0" rgba="0.08 0.08 0.09 1"/>'
            out += f'\n      <geom type="cylinder" size="0.045 0.0225" pos="{x} {y} 0.045" euler="{math.pi / 2:.6f} 0 0" {col}/>'
    out += f'\n      <geom name="limo_chassis" type="box" size="0.161 0.1 0.045" pos="0 0 0.1" {col}/>'
    out += f'\n      <geom name="limo_deck" type="box" size="0.06 0.095 0.006" pos="{LIMO_KIT_OFFSET} 0 {KIT_Z - 0.006:.4f}" {col}/>'
    return out + "\n    </body>"


skewer = "".join(skewer_xml(k, *p) for k, p in enumerate(SKEWERS))

meshes = "".join(mesh_asset(p[0]) for p in PIECES)
asset = f"\n  <asset>{meshes}{limo_assets()}\n  </asset>"
objects = ("<mujoco>" + asset + "\n  <worldbody>" + limo_xml() + kit_xml() + skewer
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
json.dump({"centers": kit_cell_centers(), "floor": KIT_Z + KIT_FLOOR, "yaw": KIT_YAW, "wall_top": KIT_Z + KIT_WALL_H, "end_top": KIT_Z + max(KIT_END_H_GREEN, KIT_END_H_RED), "cells": KIT_CELLS, "layout": CELL["name"]}, open("kit_cells.json", "w"))
print("objects.xml 생성, scene.xml 갱신 완료")
