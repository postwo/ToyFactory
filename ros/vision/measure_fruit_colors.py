#!/usr/bin/env python3
"""라벨된 사진에서 클래스별 기준 색(OpenCV Lab 중앙값, 모습이 둘로 갈리면 2개)을 다시 잰다 -> color_detector.FRUIT_COLOR_REF 에 붙여 넣는다.

조명·노출이 바뀌었을 때, 또는 사진을 더 찍어 라벨링한 뒤에 쓴다 (사진은 노출을 고정한 채 찍을 것).
  python3 -I measure_fruit_colors.py [yolo_dataset 경로] ['사진 이름 패턴, 예: box_20261124_*.jpg'] [--write]
  --write 를 주면 fruit_colors.yaml(환경 변수 GLR_FRUIT_COLORS 또는 패키지 config/)의 기준 색을 이 값으로 갱신한다(임곗값은 유지).
  안 주면 새 기준 색만 출력한다.
사진 안 박스마다 box_color 로 색을 재서(박스 안쪽 60 %, 어두운 하위 20 % 제외) 클래스별 중앙값을 낸다.
같은 사진으로 기준을 만들고 같은 사진으로 채점하면 정확도가 부풀려지니, 정확도는 leave-one-out 으로 따로 본다.
"""
import sys
from pathlib import Path

from datetime import date

import cv2

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src" / "glr_camera_server"))
from glr_camera_server.fruit_color import (FRUIT_CLASSES, PrototypeFitter,  # noqa: E402
                                           default_config)


def main():
    args = [a for a in sys.argv[1:] if a != "--write"]
    write = "--write" in sys.argv[1:]
    root = Path(args[0]) if args else Path(__file__).resolve().parent / "yolo_dataset"
    pattern = args[1] if len(args) > 1 else "*.jpg"
    names = (root / "classes.txt").read_text(encoding="utf-8").split()
    if tuple(names) != FRUIT_CLASSES:
        sys.exit("classes.txt 의 순서·이름이 FruitCatalog.CLASSES 와 다르다: %s" % names)
    cfg = default_config()
    verifier, fitter = cfg.verifier(), PrototypeFitter(l_weight=cfg.thresholds["l_weight"])
    labs = {n: [] for n in names}
    for img_path in sorted((root / "images").glob(pattern)):
        label = root / "labels" / (img_path.stem + ".txt")
        img = cv2.imread(str(img_path))
        if img is None or not label.exists():
            continue
        h, w = img.shape[:2]
        for line in label.read_text().splitlines():
            c, x, y, bw, bh = line.split()
            x, y, bw, bh = float(x) * w, float(y) * h, float(bw) * w, float(bh) * h
            labs[names[int(c)]].append(verifier.box_color(img, (x - bw / 2, y - bh / 2, x + bw / 2, y + bh / 2)))
    missing = [n for n in names if not labs[n]]
    if missing:
        sys.exit("사진이 없는 종류가 있어 기준 색을 만들 수 없다: %s" % missing)
    refs = {n: fitter.fit(labs[n]) for n in names}
    for n in names:
        print("%-6s n=%d  %s" % (n, len(labs[n]), "  ".join("(%d, %d, %d)" % tuple(round(v) for v in m) for m in refs[n])))
    if write:
        measured = {"date": date.today().isoformat(), "photos": "%s %s (%d개 박스)" % (root.name, pattern, sum(map(len, labs.values())))}
        print("갱신:", cfg.with_refs(refs, measured).dump())


if __name__ == "__main__":
    main()
