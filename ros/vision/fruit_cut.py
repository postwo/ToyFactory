"""과일 잘라내기(GrabCut): 사진 속 한 점(과일 중심 근처)에서 과일 마스크와 박스를 구한다.

label_multi.py, make_synthetic.py 가 쓴다. 카메라 없이 사진 파일만으로 동작한다 (cv2, numpy).
"""
import cv2
import numpy as np


def grabcut_mask(img, cx, cy, half_w=190, half_h=170, core=(40, 40), mid=(95, 85), scale=0.5):
    """(cx, cy) 근처의 과일 마스크(원본 크기 bool 배열)와 (x0, y0, x1, y1) 박스. 실패하면 (None, None)."""
    h, w = img.shape[:2]
    x0, x1 = max(0, cx - half_w), min(w, cx + half_w)
    y0, y1 = max(0, cy - half_h), min(h, cy + half_h)
    small = cv2.resize(img[y0:y1, x0:x1], None, fx=scale, fy=scale)
    sh, sw = small.shape[:2]
    mask = np.full((sh, sw), cv2.GC_BGD, np.uint8)

    def box(c, half):
        return (int((cx - x0 - half[0]) * scale), int((cy - y0 - half[1]) * scale),
                int((cx - x0 + half[0]) * scale), int((cy - y0 + half[1]) * scale))

    m = int(14 * scale)
    mask[m:sh - m, m:sw - m] = cv2.GC_PR_BGD
    a, b, c, d = box(0, mid)
    mask[max(b, 0):d, max(a, 0):c] = cv2.GC_PR_FGD
    a, b, c, d = box(0, core)
    mask[max(b, 0):d, max(a, 0):c] = cv2.GC_FGD
    bg = np.zeros((1, 65)); fg = np.zeros((1, 65))
    cv2.grabCut(small, mask, None, bg, fg, 6, cv2.GC_INIT_WITH_MASK)
    m = ((mask == cv2.GC_FGD) | (mask == cv2.GC_PR_FGD)).astype(np.uint8)
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(m)
    if n < 2:
        return None, None
    # 중심점을 포함한 덩어리를 고른다 (없으면 가장 큰 것)
    k = lab[min(sh - 1, int((cy - y0) * scale)), min(sw - 1, int((cx - x0) * scale))]
    if k == 0:
        k = 1 + int(np.argmax(st[1:, 4]))
    comp = (lab == k).astype(np.uint8)
    comp = cv2.morphologyEx(comp, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
    full = cv2.resize(comp, (x1 - x0, y1 - y0), interpolation=cv2.INTER_NEAREST).astype(bool)
    out = np.zeros((h, w), bool)
    out[y0:y1, x0:x1] = full
    ys, xs = np.where(out)
    return out, (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)
