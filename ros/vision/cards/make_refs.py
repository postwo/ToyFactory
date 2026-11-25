"""핸드폰으로 찍은 카드 원본(raw/card_NN_x.jpg)에서 카드만 잘라 정면으로 편 기준 그림(refs/)을 만든다.

방법
  1) 색이 있는 그림(과일과 막대기)을 덩어리로 묶어 회전 사각형을 구하고, 카드 여백 비율만큼 넓혀 카드 테두리로 본다.
     (카드와 책상이 둘 다 희어서 테두리 경계로는 잘 안 찾아진다)
  2) 그 사각형을 세로 카드(REF_W x REF_H)로 편다. 카드는 막대기가 아래, 번호가 오른쪽 아래로 오도록
     위에서 찍었다고 가정한다. 미리보기(refs_preview.jpg)로 잘림과 방향을 꼭 확인한다.
  3) 카드를 못 찾으면 그 사진은 건너뛰고 이름을 알린다 (그 장만 다시 찍으면 된다).

사용법
  python3 make_refs.py                 # raw/*.jpg → refs/*.jpg, 확인용 모음 그림 refs_preview.jpg (git 제외)
  python3 make_refs.py card_03_a       # 한 장만
"""
import argparse
import sys
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
RAW_DIR = HERE / "raw"
REF_DIR = HERE / "refs"
# 실물 카드 비율(가로:세로 약 1:1.9)에 맞춘 기준 그림 크기 [px]. SIFT 특징점이 충분하고 파일이 작도록 정했다.
REF_W, REF_H = 420, 800
WORK_MAX = 1200  # 그림 찾기는 긴 변을 이 크기로 줄여서 한다 (속도, 잡음)
SAT_MIN = 45     # 채도가 이보다 크면 그림(과일, 막대기)으로 본다. 흰 카드·책상은 20 안팎이다.
# 그림 덩어리 크기에 대한 카드 여백 비율 (card_01_a 사진에서 잼). 오른쪽 아래 번호까지 들어가도록 조금 넉넉하다.
MARGIN_X = 0.30
MARGIN_TOP = 0.05
MARGIN_BOTTOM = 0.04


def find_card_quad(img: np.ndarray):
    """사진에서 카드 네 꼭짓점(원본 좌표)을 찾는다. 못 찾으면 None.

    카드와 책상이 둘 다 희어서 카드 테두리는 잘 안 보인다. 그래서 색이 있는 그림(과일 10개와 막대기 2개)을
    덩어리로 묶어 그 회전 사각형을 구하고, 실물 카드에서 잰 여백 비율만큼 넓혀 카드 테두리로 삼는다.
    """
    scale = WORK_MAX / max(img.shape[:2])
    small = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    sat = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)[..., 1]
    mask = (sat > SAT_MIN).astype(np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((25, 25), np.uint8))
    # 사진 가장자리에 닿는 덩어리(노란 테이프, 옆 카드 등)는 먼저 지운다.
    H, W = mask.shape
    n, labels, stats, _ = cv2.connectedComponentsWithStats(mask)
    for i in range(1, n):
        x, y, w, h = stats[i, :4]
        if x == 0 or y == 0 or x + w >= W or y + h >= H:
            mask[labels == i] = 0
    # 흰 과자와 연한 블루베리는 채도가 낮아 빠지므로, 꼬치 방향(세로)으로 크게 이어 붙여 끊긴 곳을 메운다.
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((161, 9), np.uint8))
    n, labels, stats, _ = cv2.connectedComponentsWithStats(mask)
    # 그림 덩어리 = 넓이가 큰 덩어리들 (책상의 작은 얼룩은 버린다)
    keep = [i for i in range(1, n) if stats[i, cv2.CC_STAT_AREA] > 0.002 * mask.size]
    if not keep:
        return None
    ys, xs = np.where(np.isin(labels, keep))
    (cx, cy), (w, h), ang = cv2.minAreaRect(np.column_stack([xs, ys]).astype(np.float32))
    if w > h:  # 긴 변이 세로가 되도록 맞춘다
        w, h, ang = h, w, ang - 90
    if w < 0.1 * small.shape[1] or h < 2.0 * w:  # 그림이 두 줄 꼬치 모양이 아니면 거절
        return None
    rad = np.deg2rad(ang)
    ux, uy = np.array([np.cos(rad), np.sin(rad)]), np.array([-np.sin(rad), np.cos(rad)])  # 카드 가로·세로 축
    if uy[1] < 0:
        ux, uy = -ux, -uy
    left, right = w / 2 * (1 + 2 * MARGIN_X), w / 2 * (1 + 2 * MARGIN_X)
    top, bottom = h / 2 * (1 + 2 * MARGIN_TOP), h / 2 * (1 + 2 * MARGIN_BOTTOM)
    c = np.array([cx, cy])
    quad = np.array([c - left * ux - top * uy, c + right * ux - top * uy,
                     c + right * ux + bottom * uy, c - left * ux + bottom * uy], np.float32)
    return quad / scale


def rectify(img: np.ndarray, quad: np.ndarray) -> np.ndarray:
    dst = np.array([[0, 0], [REF_W - 1, 0], [REF_W - 1, REF_H - 1], [0, REF_H - 1]], np.float32)
    m = cv2.getPerspectiveTransform(quad, dst)
    # 카드가 사진 밖으로 조금 나가면 그 부분을 검게 두지 않고 카드와 비슷한 밝은 회색으로 채운다 (검은 띠의 가짜 특징점 방지).
    return cv2.warpPerspective(img, m, (REF_W, REF_H), flags=cv2.INTER_AREA,
                               borderMode=cv2.BORDER_CONSTANT, borderValue=(225, 225, 225))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("names", nargs="*", help="card_NN_x (생략하면 raw/ 전체)")
    args = ap.parse_args()
    paths = [RAW_DIR / f"{n}.jpg" for n in args.names] or sorted(RAW_DIR.glob("card_*.jpg"))
    REF_DIR.mkdir(exist_ok=True)
    tiles, failed = [], []
    for p in paths:
        img = cv2.imread(str(p))
        if img is None:
            failed.append(p.stem + " (읽기 실패)")
            continue
        quad = find_card_quad(img)
        if quad is None:
            failed.append(p.stem + " (카드 윤곽 못 찾음)")
            continue
        ref = rectify(img, quad)
        cv2.imwrite(str(REF_DIR / f"{p.stem}.jpg"), ref, [cv2.IMWRITE_JPEG_QUALITY, 92])
        tile = cv2.resize(ref, (REF_W // 2, REF_H // 2))
        cv2.putText(tile, p.stem[5:], (5, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 255), 2)
        tiles.append(tile)
    if tiles:
        cols = 10
        while len(tiles) % cols:
            tiles.append(np.full_like(tiles[0], 128))
        rows = [np.hstack(tiles[i:i + cols]) for i in range(0, len(tiles), cols)]
        cv2.imwrite(str(HERE / "refs_preview.jpg"), np.vstack(rows))
    print(f"기준 그림 {len(paths) - len(failed)}장 → {REF_DIR}")
    for f in failed:
        print("  실패:", f)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
