#!/usr/bin/env python3
"""YOLO 학습 (과일 10종). make_synthetic.py 로 만든 yolo_dataset/train_set 으로 학습한다.

실행: ~/venvs/yolo/bin/python train_yolo.py [--epochs 80] [--model yolo11n.pt] [--imgsz 960]
결과: ros/vision/runs/<name>/ (best.pt, results.csv, 혼동 행렬 등). 이 PC 의 GPU 에서 돌린다.
"""
import argparse
from pathlib import Path

from ultralytics import YOLO

HERE = Path(__file__).resolve().parent


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="yolo11n.pt")
    ap.add_argument("--epochs", type=int, default=80)
    ap.add_argument("--imgsz", type=int, default=960)
    ap.add_argument("--batch", type=int, default=8)
    ap.add_argument("--name", default="fruit10")
    a = ap.parse_args()
    model = YOLO(a.model)
    model.train(
        data=str(HERE / "yolo_dataset" / "train_set" / "dataset.yaml"),
        epochs=a.epochs, imgsz=a.imgsz, batch=a.batch, device=0, workers=4,
        project=str(HERE / "runs"), name=a.name, exist_ok=True,
        flipud=0.0, fliplr=0.5, degrees=5, mosaic=1.0, hsv_h=0.015, hsv_s=0.5, hsv_v=0.4,
        patience=30, plots=True,
    )


if __name__ == "__main__":
    main()
