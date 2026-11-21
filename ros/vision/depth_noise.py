#!/usr/bin/env python3
"""1-2: 거리별 깊이 노이즈 측정 (D435, 정렬 깊이 토픽 사용). 화면 없이 한 번 재고 끝낸다.

평평한 면을 카메라 정면에 두고 실행하면 ROI 에서 거리·유효 비율·시간 노이즈·공간 노이즈를 계산한다.
계산은 depth_analysis.py, 기록은 noise_log.py 가 맡는다. 기본값은 환경 변수로 바꾼다 (settings.py).

실행 (ROS 환경, 카메라 노드가 켜져 있어야 함):
  PYTHONNOUSERSITE=1 python3 depth_noise.py [--frames 60] [--roi 160] [--csv out.csv]
"""
import argparse
import sys

import rclpy

from camera_stream import CameraStream
from depth_analysis import analyze_noise, centered_roi
from noise_log import NoiseLog
from settings import VisionSettings


def parse_args(settings: VisionSettings) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--frames", type=int, default=settings.measure_frames, help="모을 프레임 수")
    ap.add_argument("--roi", type=int, default=settings.roi_size, help="ROI 한 변(px)")
    ap.add_argument("--cx", type=int, default=None, help="ROI 중심 x(px), 기본 화면 중앙")
    ap.add_argument("--cy", type=int, default=None, help="ROI 중심 y(px)")
    ap.add_argument("--label", default="", help="기록용 이름 (예: 목표 거리)")
    ap.add_argument("--csv", default="", help="결과를 이어 붙일 CSV (비우면 화면에만 출력)")
    return ap.parse_args()


def main() -> int:
    settings = VisionSettings.from_env()
    args = parse_args(settings)

    rclpy.init()
    stream = CameraStream(settings, buffer_size=args.frames)
    try:
        frames = stream.collect_depth(args.frames)
    except TimeoutError as e:
        print(e)
        return 1
    finally:
        stream.destroy_node()
        rclpy.shutdown()

    roi = centered_roi(frames[0].shape, args.roi, args.cx, args.cy)
    r = analyze_noise(frames, roi)
    print(f"[{args.label}] 거리 {r.dist_mm:.0f}mm | 유효 {r.valid * 100:.0f}% | "
          f"시간 노이즈 {r.temporal_mm:.2f}mm | 공간 노이즈 {r.spatial_mm:.2f}mm "
          f"(ROI {args.roi}px @({roi.cx},{roi.cy}), {args.frames}프레임)")
    if args.csv:
        NoiseLog(args.csv).append(args.label, r, args.roi, args.frames)
    return 0


if __name__ == "__main__":
    sys.exit(main())
