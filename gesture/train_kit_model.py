"""3단계(적재 감지): 학습. 본체는 kit_transfer/train.py.

1. 회차 단위 교차 검증으로 실제에 가까운 정확도와 위험한 혼동을 확인
2. 전체 데이터로 다시 학습해 models/kit_rf.joblib 에 저장

MediaPipe 가 없어도 됩니다. 좌표 CSV 와 scikit-learn 만 있으면 돌아갑니다.
"""
import argparse

from hand_gesture import GestureConfig
from hand_gesture.cli import override, run, setup_logging
from kit_transfer.collect import DATASET_CSV
from kit_transfer.train import MODEL_PATH, KitTrainer


def main():
    parser = argparse.ArgumentParser(description="박스 든 손 / 빈손 분류기 학습")
    config = GestureConfig.from_env()   # 기본값 + GESTURE_* 환경변수. 아래 옵션이 있으면 그것이 우선
    parser.add_argument("--csv", default=DATASET_CSV, help=f"좌표 CSV (기본 {DATASET_CSV})")
    parser.add_argument("--out", default=MODEL_PATH, help=f"모델 저장 경로 (기본 {MODEL_PATH})")
    parser.add_argument("--augment", type=int, help=f"학습 데이터 잡음 증강 복사본 수 (0이면 끔, 기본 {config.train.augment_copies})")
    parser.add_argument("--tune", action="store_true", help="하이퍼파라미터 탐색 (몇 분 걸림)")
    args = parser.parse_args()
    if args.augment is not None and args.augment < 0:
        parser.error("--augment는 0 이상이어야 합니다.")
    config.train = override(config.train, augment_copies=args.augment)

    setup_logging()
    KitTrainer(config, args.tune).run(args.csv, args.out)


if __name__ == "__main__":
    run(main)
