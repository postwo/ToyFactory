"""다른 프로젝트에서 가져다 쓸 모형(골판지 틀 + 과일 10개)을 ../shared_models 한곳에 만든다.

사용법: python3 export_shared.py      (pycollada 필요: pip install pycollada)
  -> shared_models/mujoco/ (tray.xml, 과일 MJCF), shared_models/urdf/ (Unity 용), shared_models.zip
"""
import os
import shutil

import mujoco

import export_fruit_urdf
import export_tray
from make_pieces import SPECS

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.normpath(os.path.join(HERE, "..", "shared_models"))

README = """# 공용 모형: 골판지 틀 + 과일 10개

| 폴더 | 용도 | 내용 |
|---|---|---|
| `mujoco/` | MuJoCo 3.x | `tray.xml`(골판지 34 x 27.5cm + 흰 틀), `<과일>.xml` 10개, `meshes/`, `textures/` |
| `urdf/` | Unity URDF Importer 등 | `<과일>.urdf` 10개, `skewers.urdf`(꼬챙이 2개), `meshes/` |

폴더 구조를 유지한 채 복사한다. 단위 m, Z축이 위.
- 틀: 원점은 판 중심의 바닥, x 가 긴 변. 골판지 윗면 z = 1mm
- 과일: 원점은 과일 중심, 구멍은 Z축 방향 지름 12mm. MuJoCo 파일은 자유 관절이 있어 떨어지고 집을 수 있다
- 틀 높이 3cm·두께 5mm, 꼬챙이 간격 14cm 는 추정값
- 과일 겉면 그림은 판매 상품 사진에서 만든 것이라, 외부에 공개하기 전에 사용 권한을 확인한다

## MuJoCo 에서 쓰기

```xml
<mujoco>
  <asset>
    <model name="tray" file="mujoco/tray.xml"/>
    <model name="kiwi" file="mujoco/kiwi.xml"/>
  </asset>
  <worldbody>
    <geom type="plane" size="1 1 0.05"/>
    <frame pos="0.4 0 0"><attach model="tray" body="tray" prefix="t_"/></frame>
    <frame pos="0.4 0 0.03"><attach model="kiwi" body="kiwi" prefix="a_"/></frame>
  </worldbody>
</mujoco>
```

## Unity 에서 쓰기

`urdf/` 를 `Assets/` 아래에 복사하고 `.urdf` 를 오른쪽 클릭 → `Import Robot from Selected URDF file` (Axis: Z Axis).

이 폴더의 파일은 `ros/sim/fr5_mujoco/export_shared.py` 로 만든다. 직접 고치지 않는다.
"""


def fmt(a):
    return " ".join(f"{x:.9g}" for x in a)


def fruit_xml(m, name):
    b = m.body(name).id
    geoms = ""
    for g in range(m.ngeom):
        if m.geom_bodyid[g] == b and m.geom_group[g] == 3:        # 충돌 상자 (가운데 구멍이 뚫린 모양)
            geoms += (f'      <geom type="box" size="{fmt(m.geom_size[g])}" pos="{fmt(m.geom_pos[g])}" quat="{fmt(m.geom_quat[g])}"'
                      f' group="3" density="600" friction="1 0.01 0.001" solref="0.005 1"/>\n')
    return f'''<mujoco model="{name}">
  <asset>
    <mesh name="{name}_mesh" file="meshes/{name}.obj"/>
    <texture name="{name}_tex" type="2d" file="textures/{name}.png"/>
    <material name="{name}_mat" texture="{name}_tex" specular="0.15" shininess="0.2"/>
  </asset>
  <worldbody>
    <body name="{name}">
      <freejoint name="joint"/>
      <geom type="mesh" mesh="{name}_mesh" material="{name}_mat" contype="0" conaffinity="0" group="1" density="0"/>
{geoms}      <site name="hole" pos="{fmt(m.site(name + "_site").pos)}" size="0.001" rgba="0 1 0 0"/>
    </body>
  </worldbody>
</mujoco>
'''


def main():
    shutil.rmtree(OUT, ignore_errors=True)
    export_tray.main()
    export_fruit_urdf.main()
    mj = os.path.join(OUT, "mujoco")
    for sub in ("meshes", "textures"):
        os.makedirs(os.path.join(mj, sub))
    m = mujoco.MjModel.from_xml_path(os.path.join(HERE, "scene.xml"))
    for name in SPECS:
        shutil.copy(os.path.join(HERE, "meshes", "pieces", f"{name}.obj"), os.path.join(mj, "meshes"))
        shutil.copy(os.path.join(HERE, "textures", f"{name}.png"), os.path.join(mj, "textures"))
        open(os.path.join(mj, f"{name}.xml"), "w").write(fruit_xml(m, name))
    os.remove(os.path.join(OUT, "urdf", "README.md"))              # 안내는 최상위 README 하나로
    open(os.path.join(OUT, "README.md"), "w").write(README)
    shutil.make_archive(OUT, "zip", os.path.dirname(OUT), os.path.basename(OUT))
    print(f"{OUT} , {OUT}.zip")


if __name__ == "__main__":
    main()
