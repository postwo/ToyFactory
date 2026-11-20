"""놓기 판정 실시간 확인 (화각을 LIMO 위로 좁힌 판). 본체는 kit_transfer/release_app.py.

    python kit_release_live.py --crop 0.1,0.3,0.9,1.0 --log data/release_log.csv

박스를 쥐고 LIMO 위로 가져와 놓고 손을 펴며 빼면 HANDED_OVER, 편 손으로 와서 박스를 쥐고 가져가면
CANCELLED(OUT_OF_ZONE) 입니다. 판정은 손이 화면 밖으로 나간 뒤에 나옵니다.
--crop 은 화면 비율 x0,y0,x1,y1 로, LIMO 위만 남기고 잘라 냅니다 (웹캠 줌으로 맞췄으면 생략).
a 로 KIT_READY 를 켜고 끕니다.

적재함 박스 유무를 함께 봅니다. 손 움직임이 '놓았다'여도 적재함에 박스가 안 보이면
CANCELLED(NO_OBJECT) 입니다 (빈손으로 주먹을 쥐고 펴는 것을 막습니다 — M1). 기준 사진은
**빈 적재함**이어야 하므로, 켠 뒤 손이 화면에 없는 첫 프레임에 자동으로 찍고 r 로 다시 찍습니다.
조명이나 적재함 모양 때문에 오판하면 --box-change-ratio 로 맞추거나 --no-box-check 로 끕니다.
"""
import argparse

from hand_gesture import GestureConfig
from hand_gesture.cli import override, parse_device, run, setup_logging
from kit_transfer.box_presence import BoxPresence, BoxPresenceConfig
from kit_transfer.release import ReleaseConfig
from kit_transfer.release_app import ReleaseLiveApp


def parse_crop(value):
    try:
        x0, y0, x1, y1 = (float(v) for v in value.split(","))
    except ValueError:
        raise argparse.ArgumentTypeError("--crop 은 x0,y0,x1,y1 (0~1 비율 네 개) 이어야 합니다.") from None
    return dict(crop_x0=x0, crop_y0=y0, crop_x1=x1, crop_y1=y1)


def main():
    parser = argparse.ArgumentParser(description="손 놓기 판정 실시간 확인")
    config = GestureConfig.from_env()
    d, b = ReleaseConfig(), BoxPresenceConfig()
    parser.add_argument("--camera", help=f"카메라 번호 또는 장치 경로 (기본 {config.camera.device})")
    parser.add_argument("--crop", type=parse_crop, help="LIMO 위만 남길 구역 x0,y0,x1,y1 (화면 비율)")
    parser.add_argument("--change-delta", type=float,
                        help=f"LIMO 위 굽힘과 앞뒤 굽힘이 이만큼 달라야 판정 (기본 {d.change_delta})")
    parser.add_argument("--box-change-ratio", type=float,
                        help=f"적재함이 이 비율 넘게 달라지면 박스가 올라온 것 (기본 {b.change_ratio})")
    parser.add_argument("--no-box-check", action="store_true",
                        help="적재함 박스 유무를 보지 않음 (손 움직임만으로 판정. M1 보장이 없어짐)")
    parser.add_argument("--log", help="프레임별 굽힘·상태를 남길 CSV 경로")
    args = parser.parse_args()

    setup_logging()
    config.camera = override(config.camera, device=None if args.camera is None else parse_device(args.camera),
                             **(args.crop or {}))
    release = override(d, change_delta=args.change_delta)
    presence = None if args.no_box_check else BoxPresence.limo_deck(
        override(b, change_ratio=args.box_change_ratio))
    ReleaseLiveApp(config, release, args.log, presence).run()


if __name__ == "__main__":
    run(main)
