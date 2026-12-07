#!/usr/bin/env python3
"""YOLO 라벨링 도구 (OpenCV 창): 사진마다 과일 박스를 마우스로 그리고 클래스 번호를 정한다.

실행 (카메라 필요 없음, 학습 가상환경이 아니어도 cv2 만 있으면 됨):
  python3 label_yolo.py

  마우스 드래그 : 박스 그리기 (그리고 나서 숫자키로 클래스 지정, 아래 클래스 목록 참고)
  1~9, 0        : 지금 그린 박스의 클래스 (classes.txt 의 1~10번째 줄. 0 이 10번째 = 스타프루트)
  u             : 마지막 박스 취소
  n / 스페이스  : 저장하고 다음 사진
  b             : 저장하고 이전 사진
  q             : 저장하고 종료
라벨은 yolo_dataset/labels/<사진이름>.txt 에 YOLO 형식(클래스 cx cy w h, 0~1)으로 저장된다.
이미 라벨이 있는 사진은 불러와서 이어서 고칠 수 있다.
클래스는 yolo_dataset/classes.txt 에 한 줄에 하나씩 쓴다.
"""
import os
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(os.environ.get("FR5_YOLO_DIR", Path(__file__).resolve().parent / "yolo_dataset"))
IMAGES, LABELS = ROOT / "images", ROOT / "labels"
SCALE = 0.6  # 1920x1080 사진을 이 비율로 줄여 보여 준다
COLORS = [(0, 0, 255), (0, 140, 255), (0, 255, 255), (0, 255, 0), (255, 255, 0), (255, 0, 0), (255, 0, 255), (128, 0, 255), (0, 128, 128), (200, 200, 200)]


FONT_PATH = "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"  # 한글 글자용 (cv2.putText 는 한글을 못 그린다)


def put_text(img, text, org, color, size=28):
    """한글 가능한 글자 그리기 (제자리 수정). color 는 BGR, org 는 글자 왼쪽 아래 기준."""
    try:
        font = ImageFont.truetype(FONT_PATH, size)
    except OSError:
        cv2.putText(img, text, org, 0, size / 40, color, 2)
        return
    pil = Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
    ImageDraw.Draw(pil).text((org[0], org[1] - size), text, font=font, fill=color[::-1], stroke_width=3, stroke_fill=(0, 0, 0))
    img[:] = cv2.cvtColor(np.array(pil), cv2.COLOR_RGB2BGR)


def key_to_class(key):
    """1~9 -> 0~8, 0 -> 9 (과일 번호표와 같은 순서). 해당 없으면 None."""
    if ord("1") <= key <= ord("9"):
        return key - ord("1")
    return 9 if key == ord("0") else None


def load_classes():
    f = ROOT / "classes.txt"
    return [l.strip() for l in f.read_text().splitlines() if l.strip()] if f.exists() else []


def read_boxes(path, w, h):
    boxes = []
    if path.exists():
        for line in path.read_text().splitlines():
            c, cx, cy, bw, bh = line.split()
            cx, cy, bw, bh = float(cx) * w, float(cy) * h, float(bw) * w, float(bh) * h
            boxes.append([int(c), int(cx - bw / 2), int(cy - bh / 2), int(cx + bw / 2), int(cy + bh / 2)])
    return boxes


def write_boxes(path, boxes, w, h):
    lines = []
    for c, x0, y0, x1, y1 in boxes:
        lines.append(f"{c} {(x0 + x1) / 2 / w:.6f} {(y0 + y1) / 2 / h:.6f} {abs(x1 - x0) / w:.6f} {abs(y1 - y0) / h:.6f}")
    path.write_text("\n".join(lines) + ("\n" if lines else ""))


def main():
    classes = load_classes()
    if not classes:
        raise SystemExit(f"{ROOT / 'classes.txt'} 에 클래스 이름을 한 줄에 하나씩 적어 주세요.")
    LABELS.mkdir(parents=True, exist_ok=True)
    files = sorted(IMAGES.glob("*.jpg"))
    state = {"drag": None, "pending": None}
    i = 0
    while 0 <= i < len(files):
        img = cv2.imread(str(files[i]))
        h, w = img.shape[:2]
        label_path = LABELS / (files[i].stem + ".txt")
        boxes = read_boxes(label_path, w, h)
        state["drag"] = state["pending"] = None

        def on_mouse(event, x, y, flags, _):
            x, y = int(x / SCALE), int(y / SCALE)
            if event == cv2.EVENT_LBUTTONDOWN:
                state["drag"] = (x, y)
                state["pending"] = None
            elif event == cv2.EVENT_MOUSEMOVE and state["drag"]:
                state["pending"] = (*state["drag"], x, y)
            elif event == cv2.EVENT_LBUTTONUP and state["drag"]:
                x0, y0 = state["drag"]
                state["drag"] = None
                if abs(x - x0) > 8 and abs(y - y0) > 8:
                    state["pending"] = (min(x0, x), min(y0, y), max(x0, x), max(y0, y))

        cv2.namedWindow("label")
        cv2.setMouseCallback("label", on_mouse)
        while True:
            view = img.copy()
            for c, x0, y0, x1, y1 in boxes:
                cv2.rectangle(view, (x0, y0), (x1, y1), COLORS[c % 10], 2)
                put_text(view, classes[c] if c < len(classes) else str(c), (x0, max(y0 - 6, 30)), COLORS[c % 10])
            if state["pending"]:
                cv2.rectangle(view, state["pending"][:2], state["pending"][2:], (255, 255, 255), 2)
            legend = "  ".join(f"{(k + 1) % 10}:{n}" for k, n in enumerate(classes[:10]))
            cv2.putText(view, f"[{i + 1}/{len(files)}] {files[i].name}  boxes {len(boxes)}", (10, 28), 0, 0.7, (0, 0, 0), 4)
            cv2.putText(view, f"[{i + 1}/{len(files)}] {files[i].name}  boxes {len(boxes)}", (10, 28), 0, 0.7, (0, 255, 0), 2)
            put_text(view, legend, (10, h - 12), (0, 255, 0), 34)
            cv2.imshow("label", cv2.resize(view, None, fx=SCALE, fy=SCALE))
            key = cv2.waitKey(30) & 0xFF
            c = key_to_class(key)
            if c is not None and state["pending"] and not state["drag"]:
                if c < len(classes):
                    boxes.append([c, *state["pending"]])
                    state["pending"] = None
            elif key == ord("u") and boxes:
                boxes.pop()
            elif key in (ord("n"), ord(" ")):
                write_boxes(label_path, boxes, w, h)
                i += 1
                break
            elif key == ord("b"):
                write_boxes(label_path, boxes, w, h)
                i = max(0, i - 1)
                break
            elif key == ord("q"):
                write_boxes(label_path, boxes, w, h)
                cv2.destroyAllWindows()
                return
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
