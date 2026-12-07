"""골판지 판과 흰 틀만 담은 MuJoCo 파일 ../shared_models/mujoco/tray.xml 을 만든다 (다른 MuJoCo 장면에서 가져다 쓰기용).

사용법: python3 export_tray.py     치수는 build_scene.py 의 BOARD_*, WALL_* 를 바꾸고 build_scene.py 다음에 다시 실행한다.
"""
import os

import mujoco

from build_scene import BOARD_D, BOARD_W, WALL_H, WALL_T

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "shared_models", "mujoco")


def geom(name, size, pos, rgba):
    f = lambda a: " ".join(f"{x:.6g}" for x in a)
    return f'      <geom name="{name}" type="box" size="{f(size)}" pos="{f(pos)}" rgba="{rgba}"/>\n'


def main():
    hw, hd, t, h = BOARD_W / 2, BOARD_D / 2, WALL_T / 2, WALL_H / 2
    white = "0.94 0.94 0.95 1"
    xml = ('<mujoco model="tray">\n'
           f'  <!-- 골판지 {BOARD_W * 100:g} x {BOARD_D * 100:g}cm (실측) + 흰 틀 높이 {WALL_H * 100:g}cm, 두께 {WALL_T * 1000:g}mm (추정).\n'
           '       원점 = 판 중심의 바닥, x = 긴 변. export_tray.py 로 만든 파일이라 직접 고치지 않는다. -->\n'
           '  <worldbody>\n    <body name="tray">\n'
           + geom("cardboard", (hw, hd, 0.0005), (0, 0, 0.0005), "0.66 0.5 0.32 1")
           + geom("wall_left", (t, hd + 2 * t, h), (-hw - t, 0, h), white)
           + geom("wall_right", (t, hd + 2 * t, h), (hw + t, 0, h), white)
           + geom("wall_front", (hw, t, h), (0, -hd - t, h), white)
           + geom("wall_back", (hw, t, h), (0, hd + t, h), white)
           + '    </body>\n  </worldbody>\n</mujoco>\n')
    os.makedirs(OUT, exist_ok=True)
    open(os.path.join(OUT, "tray.xml"), "w").write(xml)
    shown = mujoco.MjModel.from_xml_path(os.path.join(OUT, "tray.xml"))
    print(f"{OUT}/tray.xml (geom {shown.ngeom}개)")


if __name__ == "__main__":
    main()
