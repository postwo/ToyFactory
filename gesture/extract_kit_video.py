"""2단계(추출): 녹화해 둔 영상에서 관절 좌표를 뽑아 data/kit_hands.csv 에 이어 씁니다.

    python extract_kit_video.py

MediaPipe 가 도는 PC(AVX 지원)에서 실행하세요. 이미 뽑은 회차는 건너뛰므로 여러 번 돌려도 됩니다.
"""
import argparse
import logging

from hand_gesture import GestureConfig
from hand_gesture.cli import run, setup_logging
from hand_gesture.detector import HandDetector
from kit_transfer.collect import DATASET_CSV
from kit_transfer.recording import VIDEO_DIR, extract_pending

log = logging.getLogger("hand_gesture")


def main():
    parser = argparse.ArgumentParser(description="녹화 영상 → 관절 좌표 CSV")
    parser.add_argument("--csv", default=DATASET_CSV, help=f"좌표 CSV (기본 {DATASET_CSV})")
    parser.add_argument("--video-dir", default=VIDEO_DIR, help=f"영상 폴더 (기본 {VIDEO_DIR})")
    parser.add_argument("--max-frames", type=int, help="회차마다 저장할 손 프레임 최대 수 (기본: 전부)")
    args = parser.parse_args()

    setup_logging()
    config = GestureConfig.from_env()
    results = extract_pending(lambda: HandDetector(config.detector), args.csv, args.video_dir, args.max_frames)
    if not results:
        log.info("새로 뽑을 영상이 없습니다.")


if __name__ == "__main__":
    run(main)
