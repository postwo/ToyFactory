"""3단계: 실시간 확인. 본체는 hand_gesture/apps/realtime.py."""
import argparse
from dataclasses import replace

from hand_gesture import GestureConfig
from hand_gesture.apps import RealtimeApp
from hand_gesture.cli import override, parse_device, run, setup_logging


def main():
    parser = argparse.ArgumentParser(description="손동작 실시간 확인")
    config = GestureConfig.from_env()   # 기본값 + GESTURE_* 환경변수. 아래 옵션이 있으면 그것이 우선
    c = config.confirm
    parser.add_argument("--camera", help=f"카메라 번호 또는 장치 경로 (기본 {config.camera.device})")
    parser.add_argument("--window", type=int, help=f"다수결 프레임 수 (기본 {c.window})")
    parser.add_argument("--votes", type=int, help=f"확정에 필요한 같은 결과 수 (기본 {c.min_votes})")
    parser.add_argument("--min-prob", type=float, help=f"이보다 낮은 확률은 NONE (기본 {c.min_prob})")
    parser.add_argument("--no-smooth", action="store_true", help="One Euro 필터 끄기 (비교용)")
    args = parser.parse_args()

    setup_logging()
    config.confirm = override(c, window=args.window, min_votes=args.votes, min_prob=args.min_prob)
    config.camera = override(config.camera, device=None if args.camera is None else parse_device(args.camera))
    if args.no_smooth:
        config.smoothing = replace(config.smoothing, enabled=False)
    RealtimeApp(config).run()


if __name__ == "__main__":
    run(main)
