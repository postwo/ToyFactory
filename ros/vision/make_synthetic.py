#!/usr/bin/env python3
"""합성 YOLO 학습 세트 만들기: 한 개씩 찍은 과일을 5칸 박스 사진의 칸 위치로 옮겨 무작위로 섞어 배치한다.

입력 (yolo_dataset/images + labels, 라벨은 label_yolo.py 또는 직접 만든 것):
  - 한 개짜리 사진: 가운데 칸에 과일 1개 (사진 이름순으로 앞 68장)
  - 5개짜리 실물 사진: 칸마다 과일 1개 (그 뒤 18장: 11-23 9장 + 11-24 9장). 칸 위치(배경)로 쓴다.
출력 (yolo_dataset/train_set):
  images|labels / train|val
  - val : 한 개짜리 중 종류마다 5장에 1장 + 5개짜리 실물 사진 8장 (합성에 안 쓰임)
  - train : 나머지 한 개짜리 + 5개짜리 실물(×2) + 합성 N장

합성 방법: 5개짜리 사진에서 기존 과일을 지우고(inpaint), 한 개짜리 사진에서 오려낸 과일(GrabCut)을
칸마다 무작위 종류·무작위 순서로 붙인다. 가끔 빈 칸도 둔다. 사진 크기는 모두 1920x1080 이다.

실행: ~/venvs/yolo/bin/python make_synthetic.py [--n 400] [--seed 0]
"""
import argparse
import random
import shutil
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE / "yolo_dataset"
W, H = 1920, 1080
N_SINGLE = 68                 # 이름순으로 앞 68장이 한 개짜리
VAL_MULTI = (3, 4, 7, 8, 10, 12, 14, 16)  # 5개짜리 중 검증으로 떼어 두는 것 (5개짜리 안에서의 순서). 0~8: 11-23 사진, 9~17: 11-24 사진(현재 조명)


def read_labels(img_path: Path):
    p = ROOT / "labels" / (img_path.stem + ".txt")
    out = []
    for line in p.read_text().splitlines():
        c, cx, cy, w, h = line.split()
        c, cx, cy, w, h = int(c), float(cx) * W, float(cy) * H, float(w) * W, float(h) * H
        out.append((c, int(cx - w / 2), int(cy - h / 2), int(cx + w / 2), int(cy + h / 2)))
    return out


def fruit_mask(img, box, pad=14):
    """박스 안 과일 마스크(원본 크기 bool). GrabCut 이 약하면(흰 과일 등) 박스를 둥글게 채운 것으로 대신한다."""
    x0, y0, x1, y1 = box
    px0, py0, px1, py1 = max(0, x0 - pad), max(0, y0 - pad), min(W, x1 + pad), min(H, y1 + pad)
    roi = img[py0:py1, px0:px1]
    m = np.zeros(roi.shape[:2], np.uint8)
    rect = (x0 - px0, y0 - py0, x1 - x0, y1 - y0)
    try:
        cv2.grabCut(roi, m, rect, np.zeros((1, 65)), np.zeros((1, 65)), 5, cv2.GC_INIT_WITH_RECT)
        fg = ((m == cv2.GC_FGD) | (m == cv2.GC_PR_FGD)).astype(np.uint8)
    except cv2.error:
        fg = np.zeros_like(m)
    cnts, _ = cv2.findContours(fg, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    hull = np.zeros_like(fg)
    if cnts:
        cv2.fillPoly(hull, [cv2.convexHull(max(cnts, key=cv2.contourArea))], 1)
    box_area = (x1 - x0) * (y1 - y0)
    if hull.sum() < 0.6 * box_area:
        hull[:] = 0
        cv2.ellipse(hull, ((rect[0] + rect[2] / 2, rect[1] + rect[3] / 2), (rect[2] * 1.05, rect[3] * 1.05), 0), 1, -1)
        cv2.rectangle(hull, (rect[0] + rect[2] // 6, rect[1] + rect[3] // 6), (rect[0] + rect[2] * 5 // 6, rect[1] + rect[3] * 5 // 6), 1, -1)
    full = np.zeros((H, W), bool)
    full[py0:py1, px0:px1] = hull.astype(bool)
    return full


def cutout(img, box):
    """(과일 RGB 조각, 알파 0~1, 조각 안의 과일 박스)"""
    m = fruit_mask(img, box)
    ys, xs = np.where(m)
    x0, y0, x1, y1 = xs.min(), ys.min(), xs.max() + 1, ys.max() + 1
    alpha = cv2.GaussianBlur(cv2.erode(m.astype(np.uint8) * 255, np.ones((3, 3), np.uint8))[y0:y1, x0:x1], (0, 0), 2) / 255.0
    return img[y0:y1, x0:x1].copy(), alpha.astype(np.float32)


def erase(img, boxes):
    """5개짜리 사진에서 과일들을 지운 배경 (작게 줄여서 inpaint 한 뒤 지운 곳만 되붙임)."""
    m = np.zeros((H, W), np.uint8)
    for b in boxes:
        m |= fruit_mask(img, b).astype(np.uint8)
    m = cv2.dilate(m, np.ones((25, 25), np.uint8))
    sm = cv2.resize(img, None, fx=0.5, fy=0.5)
    sm = cv2.inpaint(sm, cv2.resize(m, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_NEAREST), 9, cv2.INPAINT_TELEA)
    big = cv2.resize(sm, (W, H))
    # 지운 자리는 주변 색의 부드러운 번짐으로 채우고 약한 잡음을 얹는다 (방사형 번짐 방지)
    smooth = cv2.GaussianBlur(big, (0, 0), 28).astype(np.float32)
    smooth += np.random.default_rng(0).normal(0, 2.5, smooth.shape).astype(np.float32)
    out = img.copy()
    soft = cv2.GaussianBlur(m.astype(np.float32), (0, 0), 6)[..., None]
    return np.clip(smooth * soft + out * (1 - soft), 0, 255).astype(np.uint8)


def paste(bg, patch, alpha, cx, cy, rng):
    ph, pw = patch.shape[:2]
    s = rng.uniform(0.95, 1.2)
    patch = cv2.resize(patch, None, fx=s, fy=s)
    alpha = cv2.resize(alpha, (patch.shape[1], patch.shape[0]))
    if rng.random() < 0.5:
        patch = cv2.GaussianBlur(patch, (0, 0), rng.uniform(0.4, 1.2))
    gain = rng.uniform(0.9, 1.1)
    patch = np.clip(patch.astype(np.float32) * gain, 0, 255)
    ph, pw = patch.shape[:2]
    x0, y0 = int(cx - pw / 2), int(cy - ph / 2)
    x1, y1 = x0 + pw, y0 + ph
    if x0 < 0 or y0 < 0 or x1 > W or y1 > H:
        return None
    reg = bg[y0:y1, x0:x1].astype(np.float32)
    a = alpha[..., None]
    bg[y0:y1, x0:x1] = (patch * a + reg * (1 - a)).astype(np.uint8)
    ys, xs = np.where(alpha > 0.5)
    return x0 + xs.min(), y0 + ys.min(), x0 + xs.max() + 1, y0 + ys.max() + 1


def write(out_dir, split, name, img, boxes):
    (out_dir / "images" / split).mkdir(parents=True, exist_ok=True)
    (out_dir / "labels" / split).mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out_dir / "images" / split / f"{name}.jpg"), img, [cv2.IMWRITE_JPEG_QUALITY, 93])
    lines = [f"{c} {(x0 + x1) / 2 / W:.6f} {(y0 + y1) / 2 / H:.6f} {(x1 - x0) / W:.6f} {(y1 - y0) / H:.6f}" for c, x0, y0, x1, y1 in boxes]
    (out_dir / "labels" / split / f"{name}.txt").write_text("\n".join(lines) + ("\n" if lines else ""))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=400, help="합성 사진 수")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--empty", type=float, default=0.1, help="칸이 비는 확률")
    a = ap.parse_args()
    rng = random.Random(a.seed)
    out = ROOT / "train_set"
    if out.exists():
        shutil.rmtree(out)
    files = sorted((ROOT / "images").glob("*.jpg"))
    singles, multis = files[:N_SINGLE], files[N_SINGLE:]
    if not multis:
        raise SystemExit("5개짜리 실물 사진이 없습니다.")

    # 1) 한 개짜리: 종류마다 5장에 1장을 검증으로
    by_cls = {}
    for f in singles:
        by_cls.setdefault(read_labels(f)[0][0], []).append(f)
    single_val = {f for fs in by_cls.values() for f in fs[::5]}
    pool = {c: [f for f in fs if f not in single_val] for c, fs in by_cls.items()}
    for f in singles:
        write(out, "val" if f in single_val else "train", f.stem, cv2.imread(str(f)), read_labels(f))

    # 2) 5개짜리 실물: 검증 / 학습(2번 복사해 비중을 키움)
    bases = []
    for i, f in enumerate(multis):
        img, lab = cv2.imread(str(f)), read_labels(f)
        if i in VAL_MULTI:
            write(out, "val", f.stem, img, lab)
        else:
            write(out, "train", f.stem, img, lab)
            write(out, "train", f.stem + "_dup", img, lab)
            bases.append((img, lab))

    # 3) 합성: 학습용 5개짜리를 배경으로, 학습용 한 개짜리를 오려 붙임
    print("배경 지우는 중...")
    erased = [(erase(img, [l[1:] for l in lab]), lab) for img, lab in bases]
    print("과일 오리는 중...")
    cuts = {c: [cutout(cv2.imread(str(f)), read_labels(f)[0][1:]) for f in fs] for c, fs in pool.items()}
    classes = sorted(cuts)
    made = 0
    while made < a.n:
        bg, lab = rng.choice(erased)
        img = bg.copy()
        chosen = rng.sample(classes, min(len(lab), len(classes)))  # 칸마다 서로 다른 종류
        boxes = []
        for (_, x0, y0, x1, y1), c in zip(lab, chosen):
            if rng.random() < a.empty:
                continue
            patch, alpha = rng.choice(cuts[c])
            cx, cy = (x0 + x1) / 2 + rng.uniform(-14, 14), (y0 + y1) / 2 + rng.uniform(-14, 14)
            b = paste(img, patch, alpha, cx, cy, rng)
            if b:
                boxes.append((c, *b))
        if not boxes:
            continue
        write(out, "train", f"synth_{made:04d}", img, boxes)
        made += 1
    names = [l.strip() for l in (ROOT / "classes.txt").read_text().splitlines() if l.strip()]
    (out / "dataset.yaml").write_text(
        f"path: {out}\ntrain: images/train\nval: images/val\nnames:\n" + "".join(f"  {i}: {n}\n" for i, n in enumerate(names)))
    n_tr = len(list((out / 'images' / 'train').glob('*.jpg')))
    n_va = len(list((out / 'images' / 'val').glob('*.jpg')))
    print(f"완료: train {n_tr}장 (합성 {a.n}), val {n_va}장 -> {out}")


if __name__ == "__main__":
    main()
