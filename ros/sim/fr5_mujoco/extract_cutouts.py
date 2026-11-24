"""실물 과일 크기표 사진(과일 10개 + 크기 라벨)에서 과일을 하나씩 오려 fruit_cutouts/ 에 저장한다.

사용법: python3 extract_cutouts.py [크기표 사진.png]   (인자가 없으면 환경 변수 FR5_SIZE_CHART. 예전 기본: ~/Pictures/Screenshots 의 2026-11-11 18-45-42 파일)
  -> fruit_cutouts/<이름>.png (투명 배경 RGBA). 이어서 python3 make_pieces.py 로 메쉬를 다시 만든다.
회색 배경과 다른 덩어리 중 가장 큰 10개가 과일이고, 위치(3열 x 4행)로 이름을 붙인다. 주황 크기 라벨은 작아서 걸러진다.
"""
import os
import sys

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT = os.environ.get("FR5_SIZE_CHART", "")   # 크기표 사진 경로 (인자로도 줄 수 있다)
# 사진 속 배치 (위→아래, 왼→오른)
ORDER = ["pink_strawberry", "strawberry", "blueberry", "cracker", "lemon", "grape",
         "orange", "pineapple", "kiwi", "starfruit"]


def main():
    src = sys.argv[1] if len(sys.argv) > 1 else DEFAULT
    if not src:
        sys.exit("크기표 사진 경로가 없다: 인자로 주거나 환경 변수 FR5_SIZE_CHART 를 설정한다")
    img = cv2.imread(src)
    if img is None:
        sys.exit(f"사진을 읽을 수 없음: {src}")
    bg = np.median(img.reshape(-1, 3), axis=0)
    diff = np.abs(img.astype(np.float32) - bg).max(2)
    mask = (diff > 10).astype(np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    n, lab, st, cen = cv2.connectedComponentsWithStats(mask)
    comps = sorted(range(1, n), key=lambda i: -st[i, cv2.CC_STAT_AREA])[:10]
    if len(comps) < 10:
        sys.exit("과일 10개를 찾지 못함")
    rows = sorted(comps, key=lambda i: cen[i][1])                      # 위→아래
    layout = [rows[0:3], rows[3:6], rows[6:9], rows[9:10]]
    ordered = [i for r in layout for i in sorted(r, key=lambda i: cen[i][0])]
    os.makedirs(os.path.join(HERE, "fruit_cutouts"), exist_ok=True)
    for name, i in zip(ORDER, ordered):
        x, y, w, h = st[i, :4]
        crop = img[y:y + h, x:x + w]
        edge = np.concatenate([crop[0], crop[-1], crop[:, 0], crop[:, -1]])
        lbg = np.median(edge, axis=0)                              # 이 과일 둘레의 배경색 (배경이 칸마다 조금 다름)
        d0 = np.abs(crop.astype(np.float32) - lbg).max(2)
        m = (d0 > 12).astype(np.uint8)
        m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        k, l2, s2, _ = cv2.connectedComponentsWithStats(m)
        m = (l2 == 1 + int(np.argmax(s2[1:, cv2.CC_STAT_AREA]))).astype(np.uint8)
        pad = cv2.copyMakeBorder(m, 1, 1, 1, 1, cv2.BORDER_CONSTANT, value=0)
        holes = (cv2.floodFill(pad.copy(), None, (0, 0), 2)[1] == 0)[1:-1, 1:-1]   # 안쪽 구멍 메우기
        m[holes] = 1
        d = d0
        soft = np.clip((d - 6) / 20, 0, 1) * 255
        alpha = np.where(cv2.erode(m, np.ones((3, 3), np.uint8)) > 0, 255, soft * m).astype(np.uint8)
        out = np.dstack([img[y:y + h, x:x + w], alpha])
        cv2.imwrite(os.path.join(HERE, "fruit_cutouts", f"{name}.png"), out)
        print(f"{name:16s} {w}x{h}px  비율 {w / h:.2f}")


if __name__ == "__main__":
    main()
