"""과일 모형 10개와 꼬챙이 받침대를 Unity(URDF Importer)용 URDF 로 내보낸다.

사용법: python3 export_fruit_urdf.py      (pycollada 필요: pip install pycollada)
  -> ../shared_models/urdf/<이름>.urdf, meshes/<이름>.dae + <이름>.png   (export_shared.py 가 함께 부른다)
  모양·질량·충돌 상자는 MuJoCo 장면(scene.xml)과 같다. 모형을 바꾸면 make_pieces.py, build_scene.py 다음에 다시 실행한다.
"""
import os
import shutil

import collada
import mujoco
import numpy as np

from make_pieces import SPECS

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "shared_models", "urdf")


def load_obj(path):
    v, vt, f = [], [], []
    for line in open(path):
        p = line.split()
        if p[0] == "v":
            v.append(p[1:])
        elif p[0] == "vt":
            vt.append(p[1:])
        elif p[0] == "f":
            f.append([int(c.split("/")[0]) - 1 for c in p[1:]])
    return np.array(v, np.float32), np.array(vt, np.float32), np.array(f)


def write_dae(name, path):
    v, vt, f = load_obj(os.path.join(HERE, "meshes", "pieces", f"{name}.obj"))
    fn = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])      # 면 법선(넓이 가중) → 정점 법선
    vn = np.zeros_like(v)
    for k in range(3):
        np.add.at(vn, f[:, k], fn)
    vn /= np.maximum(np.linalg.norm(vn, axis=1, keepdims=True), 1e-12)

    doc = collada.Collada()
    doc.assetInfo.upaxis = collada.asset.UP_AXIS.Z_UP
    doc.assetInfo.unitname, doc.assetInfo.unitmeter = "meter", 1.0
    img = collada.material.CImage(f"{name}-image", f"{name}.png")
    surface = collada.material.Surface(f"{name}-surface", img)
    sampler = collada.material.Sampler2D(f"{name}-sampler", surface)
    tex = collada.material.Map(sampler, "UVMap")
    effect = collada.material.Effect(f"{name}-effect", [surface, sampler], "lambert", diffuse=tex)
    mat = collada.material.Material(f"{name}-material", name, effect)
    doc.images.append(img)
    doc.effects.append(effect)
    doc.materials.append(mat)

    srcs = [collada.source.FloatSource("pos", v.ravel(), ("X", "Y", "Z")),
            collada.source.FloatSource("nrm", vn.ravel(), ("X", "Y", "Z")),
            collada.source.FloatSource("uv", vt.ravel(), ("S", "T"))]
    geom = collada.geometry.Geometry(doc, f"{name}-mesh", name, srcs)
    inputs = collada.source.InputList()
    inputs.addInput(0, "VERTEX", "#pos")
    inputs.addInput(1, "NORMAL", "#nrm")
    inputs.addInput(2, "TEXCOORD", "#uv")
    geom.primitives.append(geom.createTriangleSet(np.repeat(f.ravel()[:, None], 3, 1).ravel(), inputs, "mat"))
    doc.geometries.append(geom)
    node = collada.scene.Node(name, children=[collada.scene.GeometryNode(geom, [collada.scene.MaterialNode("mat", mat, inputs=[])])])
    scene = collada.scene.Scene("scene", [node])
    doc.scenes.append(scene)
    doc.scene = scene
    doc.write(path)


def rpy(quat):
    r = np.zeros(9)
    mujoco.mju_quat2Mat(r, quat)
    r = r.reshape(3, 3)
    return np.arctan2(r[2, 1], r[2, 2]), -np.arcsin(np.clip(r[2, 0], -1, 1)), np.arctan2(r[1, 0], r[0, 0])


def fmt(a):
    return " ".join(f"{x:.9g}" for x in a)


def urdf(m, name):
    b = m.body(name).id
    ix, iy, iz = m.body_inertia[b]
    out = f'''<?xml version="1.0"?>
<robot name="{name}">
  <link name="{name}">
    <inertial>
      <origin xyz="{fmt(m.body_ipos[b])}" rpy="{fmt(rpy(m.body_iquat[b]))}"/>
      <mass value="{m.body_mass[b]:.6g}"/>
      <inertia ixx="{ix:.6g}" ixy="0" ixz="0" iyy="{iy:.6g}" iyz="0" izz="{iz:.6g}"/>
    </inertial>
    <visual>
      <geometry><mesh filename="package://meshes/{name}.dae"/></geometry>
    </visual>
'''
    for g in range(m.ngeom):
        if m.geom_bodyid[g] == b and m.geom_group[g] == 3:        # 충돌 상자 (가운데 구멍이 뚫린 모양)
            out += f'''    <collision>
      <origin xyz="{fmt(m.geom_pos[g])}" rpy="{fmt(rpy(m.geom_quat[g]))}"/>
      <geometry><box size="{fmt(2 * m.geom_size[g])}"/></geometry>
    </collision>
'''
    return out + "  </link>\n</robot>\n"


def skewers_urdf(m):
    """꼬챙이 받침대들을 장면에 놓인 간격 그대로 URDF 하나에 담는다 (첫 번째가 원점)."""
    ids = [i for i in range(m.nbody) if m.body(i).name.startswith("skewer_stand")]
    out = '<?xml version="1.0"?>\n<robot name="skewers">\n'
    for b in ids:
        out += f'  <link name="{m.body(b).name}">\n'
        for g in range(m.ngeom):
            if m.geom_bodyid[g] != b:
                continue
            s = m.geom_size[g]
            if m.geom_type[g] == mujoco.mjtGeom.mjGEOM_BOX:
                shape = f'<box size="{fmt(2 * s)}"/>'
            else:
                shape = f'<cylinder radius="{s[0]:.6g}" length="{2 * s[1]:.6g}"/>'
            origin = f'<origin xyz="{fmt(m.geom_pos[g])}" rpy="{fmt(rpy(m.geom_quat[g]))}"/>'
            name = m.geom(g).name
            color = f'<material name="{name}_color"><color rgba="{fmt(m.geom_rgba[g])}"/></material>'
            out += f"    <visual>{origin}<geometry>{shape}</geometry>{color}</visual>\n"
            out += f"    <collision>{origin}<geometry>{shape}</geometry></collision>\n"
        out += "  </link>\n"
    for b in ids[1:]:
        out += (f'  <joint name="{m.body(b).name}_fixed" type="fixed">\n'
                f'    <parent link="{m.body(ids[0]).name}"/><child link="{m.body(b).name}"/>\n'
                f'    <origin xyz="{fmt(m.body_pos[b] - m.body_pos[ids[0]])}" rpy="0 0 0"/>\n  </joint>\n')
    return out + "</robot>\n"


def main():
    m = mujoco.MjModel.from_xml_path(os.path.join(HERE, "scene.xml"))
    shutil.rmtree(OUT, ignore_errors=True)
    os.makedirs(os.path.join(OUT, "meshes"))
    for name in SPECS:
        write_dae(name, os.path.join(OUT, "meshes", f"{name}.dae"))
        shutil.copy(os.path.join(HERE, "textures", f"{name}.png"), os.path.join(OUT, "meshes"))
        open(os.path.join(OUT, f"{name}.urdf"), "w").write(urdf(m, name))
    open(os.path.join(OUT, "skewers.urdf"), "w").write(skewers_urdf(m))
    open(os.path.join(OUT, "README.md"), "w").write(
        "# 과일 모형 URDF (Unity URDF Importer 용)\n\n"
        "1. 이 폴더를 통째로 Unity 프로젝트의 `Assets/` 아래에 복사한다.\n"
        "2. Project 창에서 `<이름>.urdf` 를 오른쪽 클릭 → `Import Robot from Selected URDF file` (Axis: Z Axis).\n"
        "3. 물체로 쓸 때는 가져온 뒤 루트의 Rigidbody / ArticulationBody 설정을 확인한다.\n\n"
        "`skewers.urdf` 는 꼬챙이 받침대 2개 (원점은 첫 받침대 바닥, 두 번째는 y 로 떨어져 있다).\n\n"
        "단위 m, Z축이 위, 원점은 과일 중심, 구멍은 Z축 방향 지름 12mm. `export_fruit_urdf.py` 로 만든 파일이라 직접 고치지 않는다.\n")
    print(f"URDF {len(SPECS)}개 → {os.path.normpath(OUT)}")


if __name__ == "__main__":
    main()
