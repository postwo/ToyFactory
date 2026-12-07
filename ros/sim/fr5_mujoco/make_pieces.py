"""과일 컷아웃 사진(fruit_pieces_hq.zip)에서 모형 10개의 메쉬(OBJ)와 텍스처(PNG)를 만든다.

사용법: python3 make_pieces.py [PNG 폴더 또는 zip]   (기본 fruit_cutouts/, 먼저 python3 extract_cutouts.py 로 만든다)
  실물 크기(가로x높이)는 아래 DIMS 에 있다 (판매 페이지 표기).
  -> meshes/pieces/<이름>.obj, textures/<이름>.png, pieces_info.json 생성
  -> 이어서 python3 build_scene.py 로 objects.xml / scene.xml 을 갱신

만드는 방법
  1) 사진의 알파(투명도) 윤곽 = 모형의 x-z 평면 단면. 사진 그대로 앞·뒷면 텍스처로 쓴다.
  2) y 방향 두께를 준다. flat = 납작하게 곧게 압출, dome = 가장자리로 갈수록 둥글게 부푼 구슬.
  3) 위에서 본 정중앙(x=0, y=0)에 위아래(z)로 관통하는 원형 꼬챙이 구멍(반지름 H)을 뚫는다.
  4) 부호 있는 거리장(SDF)을 격자에 만들고 surface nets 로 메쉬화한다.
"""
import glob
import json
import os
import sys
import zipfile

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
H = 0.006         # 구멍 반지름 (지름 12mm 원형, 실측)
# 실물 크기 (가로 x 높이, m) — 판매 페이지 표기. 가로 = 사진의 폭, 높이 = 꼬챙이를 따라 쌓이는 방향
DIMS = {
    "pink_strawberry": (0.034, 0.032), "strawberry": (0.033, 0.032), "blueberry": (0.032, 0.027),
    "cracker": (0.030, 0.030), "lemon": (0.032, 0.032), "grape": (0.034, 0.033),
    "orange": (0.036, 0.022), "pineapple": (0.034, 0.025), "kiwi": (0.033, 0.030),
    "starfruit": (0.035, 0.035),
}
VOXEL = 0.0008    # 격자 간격 (0.8mm)
TEX = 512         # 텍스처 한 변 픽셀

# 이름: (사진 파일, 종류, 반두께 m, 사진 회전 각도(도) 또는 "auto")
# 반두께 = 그리퍼가 집는 폭/2. 2026-12-04 실물 두께: 분홍딸기 34, 딸기 33, 블루베리 34, 용과(cracker) 26, 레몬 26,
# 포도 31, 오렌지 26, 파인애플 26, 키위 26, 스타프루트 25 mm
SPECS = {
    "starfruit":       ("starfruit.png",           "flat", 0.0125, 0),
    "blueberry":       ("blueberry.png",      "dome", 0.0170, 0),
    "pineapple":       ("pineapple.png",      "flat", 0.0130, 0),
    "strawberry":      ("strawberry.png", "dome", 0.0165, 0),
    "lemon":           ("lemon.png",          "flat", 0.0130, 0),
    "grape":           ("grape.png",    "dome", 0.0155, 0),
    "pink_strawberry": ("pink_strawberry.png", "dome", 0.0170, 0),
    "kiwi":            ("kiwi.png",           "flat", 0.0130, 0),
    "cracker":         ("cracker.png",        "flat", 0.0130, 0),
    "orange":          ("orange.png",         "flat", 0.0130, 0),
}


def load_images(src):
    if src.endswith(".zip"):
        with zipfile.ZipFile(src) as z:
            return {os.path.basename(n): cv2.imdecode(np.frombuffer(z.read(n), np.uint8), cv2.IMREAD_UNCHANGED)
                    for n in z.namelist() if n.endswith(".png")}
    return {os.path.basename(f): cv2.imread(f, cv2.IMREAD_UNCHANGED) for f in glob.glob(os.path.join(src, "*.png"))}


def rotate(img, angle):
    h, w = img.shape[:2]
    m = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1)
    cos, sin = abs(m[0, 0]), abs(m[0, 1])
    nw, nh = int(h * sin + w * cos), int(h * cos + w * sin)
    m[0, 2] += nw / 2 - w / 2
    m[1, 2] += nh / 2 - h / 2
    return cv2.warpAffine(img, m, (nw, nh), flags=cv2.INTER_CUBIC, borderValue=(0, 0, 0, 0))


def crop_to_alpha(img):
    ys, xs = np.nonzero(img[..., 3] > 127)
    return img[ys.min():ys.max() + 1, xs.min():xs.max() + 1]


def prepare(img, angle):
    """회전·자르기 후 (RGB 텍스처 512², 마스크, 가로세로 픽셀) 반환. 투명 부분은 가장자리 색으로 채움."""
    if angle == "auto":
        cs, _ = cv2.findContours((img[..., 3] > 127).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        (_, _), (_, _), a = cv2.minAreaRect(max(cs, key=cv2.contourArea))
        angle = a if a < 45 else a - 90
    if angle:
        img = rotate(img, angle)
    img = crop_to_alpha(img)
    mask = (img[..., 3] > 127).astype(np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    # 가장자리 헤일로 제거: 안쪽 3px 만 믿고 바깥은 가까운 색으로 번지게 채움
    core = cv2.erode(mask, np.ones((7, 7), np.uint8))
    rgb = img[..., :3].copy()
    rgb = cv2.inpaint(rgb, (1 - core).astype(np.uint8) * 255, 6, cv2.INPAINT_TELEA)
    for _ in range(3):  # inpaint 가 못 채운 먼 곳 보정
        rgb = cv2.dilate(rgb, np.ones((3, 3), np.uint8)) * (1 - core)[..., None] + rgb * core[..., None]
    return rgb, mask


def signed_dist(mask, px):
    """마스크 안쪽은 음수, 바깥은 양수인 거리(m)."""
    inside = cv2.distanceTransform(mask, cv2.DIST_L2, 5)
    outside = cv2.distanceTransform(1 - mask, cv2.DIST_L2, 5)
    return (outside - inside) * px


def surface_nets(f, origin, step):
    """f<0 이 안쪽인 3D 격자에서 메쉬 추출 (naive surface nets). (verts, faces) 반환."""
    nx, ny, nz = f.shape
    neg = f < 0
    c = np.stack([neg[i:nx - 1 + i, j:ny - 1 + j, k:nz - 1 + k] for i in (0, 1) for j in (0, 1) for k in (0, 1)])
    cell = c.any(0) & ~c.all(0)
    idx = -np.ones(cell.shape, np.int64)
    ci = np.argwhere(cell)
    idx[cell] = np.arange(len(ci))
    corners = [(i, j, k) for i in (0, 1) for j in (0, 1) for k in (0, 1)]
    edges = [(a, b) for a in range(8) for b in range(a + 1, 8)
             if sum(x != y for x, y in zip(corners[a], corners[b])) == 1]
    acc, cnt = np.zeros((len(ci), 3)), np.zeros(len(ci))
    for a, b in edges:
        pa, pb = ci + corners[a], ci + corners[b]
        fa, fb = f[tuple(pa.T)], f[tuple(pb.T)]
        m = (fa < 0) != (fb < 0)
        t = fa[m] / (fa[m] - fb[m])
        acc[m] += pa[m] + t[:, None] * (pb[m] - pa[m])
        cnt[m] += 1
    verts = origin + acc / cnt[:, None] * step
    faces = []
    for ax in range(3):  # 부호가 바뀌는 격자 변마다, 그 변을 둘러싼 4칸을 이어 사각형 하나
        u, v = [(1, 2), (0, 2), (0, 1)][ax]
        lo, hi = [slice(None)] * 3, [slice(None)] * 3
        lo[ax], hi[ax] = slice(0, -1), slice(1, None)
        a, b = f[tuple(lo)], f[tuple(hi)]
        e = np.argwhere((a < 0) != (b < 0))
        flip = (a[tuple(e.T)] < 0) ^ (ax == 1)  # y 는 (u,v)=(x,z) 순서가 반시계가 아니라 뒤집힘
        quad = []
        for du, dv in [(-1, -1), (0, -1), (0, 0), (-1, 0)]:
            q = e.copy()
            q[:, u] += du
            q[:, v] += dv
            ok = (q >= 0).all(1) & (q < np.array(cell.shape)).all(1)
            quad.append(np.where(ok, idx[tuple(np.clip(q, 0, np.array(cell.shape) - 1).T)], -1))
        quad = np.stack(quad, 1)
        good = (quad >= 0).all(1)
        for q, fl in zip(quad[good], flip[good]):
            q = q[::-1] if fl else q
            faces += [(q[0], q[1], q[2]), (q[0], q[2], q[3])]
    return verts, np.array(faces)


def orient_outward(verts, faces):
    """삼각형이 바깥을 보도록 감는 방향을 통일(부피 부호로 판정)."""
    a, b, c = (verts[faces[:, i]] for i in range(3))
    if np.einsum("ij,ij->i", a, np.cross(b, c)).sum() < 0:
        faces = faces[:, ::-1]
    return faces


def build(name, spec, img, fix=(1.0, 1.0)):
    _, kind, thick, angle = spec
    rgb, mask = prepare(img, angle)
    hpx, wpx = mask.shape
    dw, dh = DIMS[name][0] * fix[0], DIMS[name][1] * fix[1]   # fix: 메쉬화 과정의 오차 보정 배율
    hpx = int(round(wpx * dh / dw))                # 사진 비율이 표기와 달라도 가로·높이가 모두 표기값이 되도록 세로를 늘이거나 줄임
    mask = cv2.resize(mask, (wpx, hpx), interpolation=cv2.INTER_NEAREST)
    rgb = cv2.resize(rgb, (wpx, hpx), interpolation=cv2.INTER_AREA)
    px = dw / wpx                                  # 픽셀 하나의 실제 크기(m)
    sd = signed_dist(mask, px)
    # 구멍 높이 기준점(site): 단면 안쪽에서 가장 깊은 점의 높이. 가로 위치는 항상 정중앙
    dpt = -sd
    hy, hx = np.unravel_index(np.argmax(cv2.GaussianBlur(dpt, (0, 0), 3)), dpt.shape)
    ox, oz = wpx / 2, hpx / 2                      # 몸체 원점 = 윤곽 상자의 중심
    to_px = lambda x, z: (ox + x / px, oz - z / px)

    x0, x1, z0, z1 = -wpx / 2 * px, wpx / 2 * px, -hpx / 2 * px, hpx / 2 * px
    pad = 3 * VOXEL
    xs = np.arange(x0 - pad, x1 + pad, VOXEL)
    ys = np.arange(-thick - pad, thick + pad, VOXEL)
    zs = np.arange(z0 - pad, z1 + pad, VOXEL)
    X, Y, Z = np.meshgrid(xs, ys, zs, indexing="ij")
    pxs, pys = to_px(X, Z)
    sd2 = cv2.remap(sd.astype(np.float32), pxs[:, 0, :].astype(np.float32), pys[:, 0, :].astype(np.float32),
                    cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=float(sd.max()))[:, None, :]
    if kind == "flat":
        h = thick
    else:  # 가장자리에서 0, 가장 깊은 안쪽 점에서 최대 두께가 되는 구형 단면
        d = np.clip(-sd2 / dpt.max(), 0, 1)
        h = (thick - 0.0008) * np.sqrt(1 - (1 - d) ** 2) + 0.0008
    holex = 0.0
    # 구멍 주변은 표면이 얇아져 구멍이 밖으로 새지 않도록 최소 두께를 보장
    h = np.maximum(h, np.sqrt(np.maximum((H + 0.0015) ** 2 - (X - holex) ** 2, 0)))
    body = np.maximum(sd2, np.abs(Y) - h)
    hole = np.hypot(X - holex, Y) - H
    field = np.maximum(body, -hole)
    verts, faces = surface_nets(field, np.array([xs[0], ys[0], zs[0]]), VOXEL)
    faces = orient_outward(verts, faces)

    u, v = to_px(verts[:, 0], verts[:, 2])
    uv = np.stack([np.clip(u / wpx, 0, 1), np.clip(v / hpx, 0, 1)], 1)
    rgb = cv2.resize(rgb, (TEX, TEX), interpolation=cv2.INTER_AREA)  # 비율 대신 0~1 로 늘려 매핑
    cv2.imwrite(os.path.join(HERE, "textures", f"{name}.png"), rgb)

    with open(os.path.join(HERE, "meshes", "pieces", f"{name}.obj"), "w") as fo:
        fo.write("".join(f"v {a:.5f} {b:.5f} {c:.5f}\n" for a, b, c in verts))
        fo.write("".join(f"vt {a:.4f} {1 - b:.4f}\n" for a, b in uv))
        fo.write("".join(f"f {a + 1}/{a + 1} {b + 1}/{b + 1} {c + 1}/{c + 1}\n" for a, b, c in faces))

    # 구멍 높이(z)에서 구멍 양옆 몸체 폭 → 충돌용 사각 링 크기에 사용
    row = mask[int(round(hy))]
    cols = np.nonzero(row)[0]
    return {
        "half_w": float(np.ptp(verts[:, 0]) / 2), "half_h": float(np.ptp(verts[:, 2]) / 2), "half_t": thick,
        "hole_x": float(holex), "hole_z": float((oz - hy) * px),
        "ring_left": float((ox - cols.min()) * px), "ring_right": float((cols.max() - ox) * px),
        "verts": len(verts), "faces": len(faces),
    }


def main():
    src = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "fruit_cutouts")   # extract_cutouts.py 가 만든 실물 크기 컷아웃
    imgs = load_images(src)
    os.makedirs(os.path.join(HERE, "meshes", "pieces"), exist_ok=True)
    os.makedirs(os.path.join(HERE, "textures"), exist_ok=True)
    info = {}
    for name, spec in SPECS.items():
        if spec[0] not in imgs:
            sys.exit(f"{src} 에 {spec[0]} 가 없음")
        fix = np.ones(2)
        for _ in range(3):                         # 만든 메쉬의 크기를 재서 표기값에 맞도록 다시 만든다
            info[name] = build(name, spec, imgs[spec[0]], fix)
            fix *= np.array(DIMS[name]) / (2 * np.array([info[name]["half_w"], info[name]["half_h"]]))
        i = info[name]
        print(f"{name:16s} 크기 {i['half_w']*2000:.1f}x{i['half_h']*2000:.1f}mm (목표 {DIMS[name][0]*1000:.0f}x{DIMS[name][1]*1000:.0f}) 정점 {i['verts']:6d} 삼각형 {i['faces']:6d}  구멍 위치 x={i['hole_x']*1000:+.1f}mm z={i['hole_z']*1000:+.1f}mm")
    with open(os.path.join(HERE, "pieces_info.json"), "w") as f:
        json.dump(info, f, indent=1)


if __name__ == "__main__":
    main()
