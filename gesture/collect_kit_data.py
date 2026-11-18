"""2단계: 키트박스 적재 감지용 데이터 수집. 본체는 kit_transfer/collect.py.

    python collect_kit_data.py --person jjh --light bright

b(박스 든 손) / e(빈손) 를 누르면 2초 뒤 손이 보이는 프레임 100개를 data/kit_hands.csv 에 저장합니다.
회차마다 사람·조명·손은 data/kit_hands_sessions.csv 에 남습니다.
화면의 하늘색 사각형은 zones.yaml 구역입니다. 작업대 테이프와 맞는지 확인하세요.
"""
import argparse

from hand_gesture import GestureConfig
from hand_gesture.cli import override, parse_device, run, setup_logging
from kit_transfer.collect import DATASET_CSV, KitCollectApp
from kit_transfer.zones import Zones


def main():
    parser = argparse.ArgumentParser(description="박스 든 손 / 빈손 데이터 수집")
    config = GestureConfig.from_env()
    parser.add_argument("--person", required=True, help="수집하는 사람 (예: jjh)")
    parser.add_argument("--light", required=True, choices=["bright", "dark"], help="조명 조건")
    parser.add_argument("--camera", help=f"카메라 번호 또는 장치 경로 (기본 {config.camera.device})")
    parser.add_argument("--count", type=int, help=f"한 회차에 저장할 프레임 수 (기본 {config.collect.count})")
    parser.add_argument("--delay", type=float, help=f"키를 누른 뒤 대기 시간(초) (기본 {config.collect.delay})")
    parser.add_argument("--csv", default=DATASET_CSV, help=f"저장 파일 (기본 {DATASET_CSV})")
    parser.add_argument("--no-zones", action="store_true", help="구역 표시 끄기")
    args = parser.parse_args()

    setup_logging()
    config.camera = override(config.camera, device=None if args.camera is None else parse_device(args.camera))
    config.collect = override(config.collect, count=args.count, delay=args.delay)
    zones = None if args.no_zones else Zones.load()
    KitCollectApp(config, args.person, args.light, args.csv, zones).run()


if __name__ == "__main__":
    run(main)
