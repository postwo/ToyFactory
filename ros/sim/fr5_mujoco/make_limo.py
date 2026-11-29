"""Unity 용 LIMO 메쉬(DAE)를 MuJoCo 용 OBJ 로 바꾼다 (면 수를 줄이고 색별로 나눔).

사용법: python3 make_limo.py      (pycollada, fast-simplification 필요)
  -> meshes/limo/*.obj, limo_parts.json  -> 이어서 python3 build_scene.py
원본: unity/Packing_MediaPipe/Assets/ToyFactory/URDF/limo (AgileX, BSD 3-Clause). 배치 값은 같은 폴더 limo.urdf 를 따른다.
"""
import json
import os
import shutil

import collada
import fast_simplification
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "../../../unity/Packing_MediaPipe/Assets/ToyFactory/URDF/limo/meshes")
OUT = os.path.join(HERE, "meshes", "limo")
TARGET = {"limo_base": 40000, "limo_wheel": 5000}       # 남길 삼각형 수 (대략)


def load(name):
    """색(RGB)별 삼각형 목록 {색: (n,3,3)}."""
    doc = collada.Collada(os.path.join(SRC, f"{name}.dae"))
    groups = {}
    for geom in doc.scene.objects("geometry"):
        for prim in geom.primitives():
            tri = prim if hasattr(prim, "vertex_index") else prim.triangleset()
            if len(tri) == 0:
                continue
            effect = getattr(tri.material, "effect", None)
            d = getattr(effect, "diffuse", None)
            color = tuple(round(float(c), 1) for c in d[:3]) if isinstance(d, tuple) else (0.2, 0.2, 0.2)
            groups.setdefault(color, []).append(np.asarray(tri.vertex)[np.asarray(tri.vertex_index)])
    return {c: np.concatenate(v) for c, v in groups.items()}


def main():
    shutil.rmtree(OUT, ignore_errors=True)
    os.makedirs(OUT)
    shutil.copy(os.path.join(SRC, "LICENSE.txt"), OUT)
    parts = {}
    for name, target in TARGET.items():
        groups = load(name)
        total = sum(len(t) for t in groups.values())
        parts[name] = []
        for k, (color, tris) in enumerate(sorted(groups.items(), key=lambda kv: -len(kv[1]))):
            v, inv = np.unique(np.round(tris.reshape(-1, 3), 4), axis=0, return_inverse=True)
            f = inv.reshape(-1, 3)
            f = f[(f[:, 0] != f[:, 1]) & (f[:, 1] != f[:, 2]) & (f[:, 0] != f[:, 2])]
            want = max(int(target * len(tris) / total), 200)
            if len(f) > want:
                v, f = fast_simplification.simplify(v.astype(np.float32), f.astype(np.int32), 1 - want / len(f))
            used = np.unique(f)
            if len(used) < 4 or np.linalg.matrix_rank(v[used] - v[used].mean(0), tol=1e-5) < 3:    # MuJoCo 는 납작한 메쉬를 받지 않음
                continue
            remap = -np.ones(len(v), int)
            remap[used] = np.arange(len(used))
            path = f"{name}_{k}.obj"
            with open(os.path.join(OUT, path), "w") as fo:
                fo.write("".join(f"v {a:.4f} {b:.4f} {c:.4f}\n" for a, b, c in v[used]))
                fo.write("".join(f"f {a + 1} {b + 1} {c + 1}\n" for a, b, c in remap[f]))
            parts[name].append({"file": path, "rgb": color, "faces": int(len(f))})
        print(name, f"삼각형 {total} → {sum(p['faces'] for p in parts[name])}, 색 {len(parts[name])}가지")
    json.dump(parts, open(os.path.join(HERE, "limo_parts.json"), "w"))


if __name__ == "__main__":
    main()
