"""1단계: 데이터 수집. 본체는 hand_gesture/apps/collect.py.

키를 누르면 2초 뒤 손이 보이는 프레임 100개를 data/gestures.csv에 저장합니다.
키를 한 번 누를 때마다 수집 회차(session) 번호가 하나씩 늘어납니다.
"""
import argparse

from hand_gesture import GestureConfig
from hand_gesture.apps import CollectApp
from hand_gesture.cli import override, parse_device, run, setup_logging


def main():
    parser = argparse.ArgumentParser(description="손동작 데이터 수집")
    config = GestureConfig.from_env()   # 기본값 + GESTURE_* 환경변수. 아래 옵션이 있으면 그것이 우선
    parser.add_argument("--camera", help=f"카메라 번호 또는 장치 경로 (기본 {config.camera.device})")
    parser.add_argument("--count", type=int, help=f"한 회차에 저장할 프레임 수 (기본 {config.collect.count})")
    parser.add_argument("--delay", type=float, help=f"키를 누른 뒤 대기 시간(초) (기본 {config.collect.delay})")
    args = parser.parse_args()

    setup_logging()
    config.camera = override(config.camera, device=None if args.camera is None else parse_device(args.camera))
    config.collect = override(config.collect, count=args.count, delay=args.delay)
    CollectApp(config).run()


if __name__ == "__main__":
    run(main)
