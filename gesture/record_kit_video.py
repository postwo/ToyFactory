"""2단계(녹화): 손 검출 없이 영상만 찍어 둔다. 본체는 kit_transfer/recording.py.

    python record_kit_video.py --person jjh --light bright

b(박스 든 손) / e(빈손) 를 누르면 5초 뒤 5초 동안 data/kit_videos/ 에 영상을 저장합니다. x 는 녹화 취소.
좌표는 MediaPipe 가 도는 PC 에서 extract_kit_video.py 로 뽑습니다.
"""
import argparse

from hand_gesture import GestureConfig
from hand_gesture.cli import override, parse_device, run, setup_logging
from kit_transfer.collect import DATASET_CSV
from kit_transfer.recording import VIDEO_DIR, RecordApp
from kit_transfer.zones import Zones


def main():
    parser = argparse.ArgumentParser(description="박스 든 손 / 빈손 영상 녹화")
    config = GestureConfig.from_env()
    parser.add_argument("--person", required=True, help="찍히는 사람 (예: jjh)")
    parser.add_argument("--light", required=True, choices=["bright", "dark"], help="조명 조건")
    parser.add_argument("--duration", type=float, default=5.0, help="한 회차 녹화 시간(초) (기본 5)")
    parser.add_argument("--camera", help=f"카메라 번호 또는 장치 경로 (기본 {config.camera.device})")
    parser.add_argument("--delay", type=float, default=5.0, help="키를 누른 뒤 준비 시간(초) (기본 5)")
    parser.add_argument("--csv", default=DATASET_CSV, help="좌표 CSV (회차 번호가 겹치지 않게 확인만 함)")
    parser.add_argument("--video-dir", default=VIDEO_DIR, help=f"영상 폴더 (기본 {VIDEO_DIR})")
    parser.add_argument("--no-zones", action="store_true", help="구역 표시 끄기")
    args = parser.parse_args()

    setup_logging()
    config.camera = override(config.camera, device=None if args.camera is None else parse_device(args.camera))
    config.collect = override(config.collect, delay=args.delay)
    zones = None if args.no_zones else Zones.load()
    RecordApp(config, args.person, args.light, args.duration, args.csv, args.video_dir, zones).run()


if __name__ == "__main__":
    run(main)
