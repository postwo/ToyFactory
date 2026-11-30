"""실물 셀 장면(real_cell.xml)을 실측값으로 만든다.

  python3 build_real_cell.py
  python3 build_real_cell.py --view                      # 만들고 scan_limo 자세로 보기
  python3 build_real_cell.py --view --joints j1 ... j6   # pose_tool show 의 관절값 [deg] 으로 보기

좌표계는 FR5 base_link 와 같다 (저장 자세 33개 비교: 평균 2.3mm, 최대 4.5mm).
학습용 scene.xml / fr5_env.py 와는 배치가 다르며 서로 영향이 없다 (학습 환경에는 아직 반영하지 않았다).
모형 모양과 꼬챙이·키트박스 치수는 build_scene.py 를 그대로 쓴다.
"""
import argparse
import math
import re

import build_scene as scene   # 불러오면 학습용 objects.xml, scene.xml, kit_cells.json 도 같은 내용으로 다시 쓴다

# ===== 2026-11-29 실측값 [m] =====
TABLE_Z = -0.061                       # 손목 카메라 깊이 (scan_limo, LIMO 주변 테이블 -59 ~ -64mm)
KIT_FLOOR_TOP = 0.087                  # 키트박스 칸 바닥 윗면 (빈 칸 깊이)
# 꼬챙이 x, y: 삽입한 TCP (dragonfruit 1번, starfruit 2번). 파지 위치에 따라 몇 mm 틀릴 수 있다
SKEWERS = [(-0.6855, -0.2705), (-0.6670, -0.1150)]
# 키트박스: scan_limo 에서 읽은 구멍 좌표 5개에 맞춘 중심. 초록 끝이 -y
KIT_CENTER = (-0.4775, -0.6245)
KIT_YAW = math.pi / 2
KIT_T = 0.002                          # 칸막이 두께: 구멍 간격 평균 42mm 에 맞춤 (자로 재지는 않음)
# LIMO: 앞이 +x (로봇 쪽). 방향과 키트박스-차체 중심 차이는 화면에서 본 추정
LIMO_YAW = 0.0
# 시작 팔 자세: scan_limo 의 관절값 [deg]
ARM_DEG = (-123.995, -140.114, -23.833, -97.759, 80.617, 55.436)
# 시작 과일 배치: 키트 안은 구멍의 x, y / 꼬챙이에 꽂힌 것은 막대 번호. cracker = 실물의 dragonfruit
IN_KIT = {"orange": (-0.4790, -0.5424), "pink_strawberry": (-0.4767, -0.6697), "blueberry": (-0.4764, -0.7112)}
ON_SKEWER = {"cracker": 0, "starfruit": 1}
# =================================


def piece_pose(name):
    """모형 몸체의 (x, y, z, yaw). 구멍 중심이 목표 x, y 에 오게 한다."""
    info = scene.INFO[name]
    if name in IN_KIT:
        (x, y), z, yaw = IN_KIT[name], KIT_FLOOR_TOP, KIT_YAW
    else:
        (x, y), z, yaw = SKEWERS[ON_SKEWER[name]], TABLE_Z + 2 * scene.HANDLE_HALF_LEN, 0.0
    return (x - info["hole_x"] * math.cos(yaw), y - info["hole_x"] * math.sin(yaw), z + info["half_h"] + 0.0003, yaw)


def view(joints_deg):
    """팔을 joints_deg 에 놓고 뷰어를 연다 (mujoco.viewer 명령은 keyframe 을 적용하지 않아 0도 자세로 열린다)."""
    import mujoco
    import mujoco.viewer
    model = mujoco.MjModel.from_xml_path("real_cell.xml")
    data = mujoco.MjData(model)
    mujoco.mj_resetDataKeyframe(model, data, 0)
    for i, angle in enumerate(joints_deg):
        data.qpos[model.joint(f"j{i + 1}").qposadr[0]] = data.ctrl[i] = math.radians(angle)
    mujoco.mj_forward(model, data)
    print("TCP [mm]", (data.site("tcp").xpos * 1000).round(1))
    mujoco.viewer.launch(model, data)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--view", action="store_true", help="만든 뒤 뷰어를 연다")
    parser.add_argument("--joints", type=float, nargs=6, default=ARM_DEG, help="보기 자세 관절값 [deg]")
    args = parser.parse_args()
    kit_z = KIT_FLOOR_TOP - scene.KIT_FLOOR          # 키트박스 바닥판 밑면 = LIMO 적재면
    scene.KIT_CENTER, scene.KIT_YAW, scene.KIT_T = KIT_CENTER, KIT_YAW, KIT_T
    scene.LIMO_YAW = LIMO_YAW
    scene.LIMO_POS = (KIT_CENTER[0] - scene.LIMO_KIT_OFFSET * math.cos(LIMO_YAW),
                      KIT_CENTER[1] - scene.LIMO_KIT_OFFSET * math.sin(LIMO_YAW))
    on_table = lambda xml: f'\n    <body pos="0 0 {TABLE_Z}">{xml}\n    </body>'

    scene.KIT_Z = kit_z - TABLE_Z                    # LIMO 는 테이블 기준 높이로 그린다
    limo = on_table(scene.limo_xml())
    scene.KIT_Z = kit_z
    kit = scene.kit_xml()
    skewers = on_table("".join(scene.skewer_xml(k, *p) for k, p in enumerate(SKEWERS)))

    names = list(IN_KIT) + list(ON_SKEWER)
    pieces, piece_q = "", []
    for name in names:
        x, y, z, yaw = piece_pose(name)
        quat = f"{math.cos(yaw / 2):.6f} 0 0 {math.sin(yaw / 2):.6f}"
        xml = scene.piece_xml(name, x, y)
        pieces += re.sub(r'<body name="\w+" pos="[^"]*">', f'<body name="{name}" pos="{x:.5f} {y:.5f} {z:.5f}" quat="{quat}">', xml, count=1)
        piece_q.append(f"{x:.5f} {y:.5f} {z:.5f} {quat}")

    assets = "".join(scene.mesh_asset(n) for n in names) + scene.limo_assets()
    with open("real_objects.xml", "w") as f:
        f.write(f"<mujoco>\n  <asset>{assets}\n  </asset>\n  <worldbody>{limo}{kit}{skewers}{pieces}\n  </worldbody>\n</mujoco>\n")

    arm = " ".join(f"{math.radians(a):.5f}" for a in ARM_DEG)
    key = (f'<keyframe>\n    <key name="home"\n         qpos="{arm} 0 0 {" ".join(piece_q)}"\n'
           f'         ctrl="{arm} 0"/>\n  </keyframe>')
    with open("scene.xml") as f:
        text = f.read()
    for old, new in (('model="fr5_scene"', 'model="fr5_real_cell"'),
                     ('<include file="objects.xml"/>', '<include file="real_objects.xml"/>'),
                     ('<geom name="floor" type="plane"', f'<geom name="floor" type="plane" pos="0 0 {TABLE_Z}"')):
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    with open("real_cell.xml", "w") as f:
        f.write(re.sub(r"<keyframe>.*?</keyframe>", key, text, flags=re.S))
    print("real_cell.xml, real_objects.xml 생성", flush=True)
    if args.view:
        view(args.joints)


if __name__ == "__main__":
    main()
