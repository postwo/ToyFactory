#!/usr/bin/env python3
"""YOLO + 색 검증(카메라 서버 파이프라인) 결과를 로봇 좌표(작업 좌표계 0, mm)로 출력한다.

검출·판정은 PerceptionPipeline, 좌표 변환은 HandEye.to_base 를 그대로 쓴다. 로봇은 움직이지 않고 접속도 하지 않는다.
사진을 찍을 때의 TCP 자세는 --pose(저장된 자세 이름) 또는 --tcp(pose_tool show 의 값)로 알려 준다.
팔이 실제로 그 자세에 있어야 좌표가 맞는다.

  source /opt/ros/humble/setup.bash
  export ROS_DOMAIN_ID=87 FR5_COMPRESSED=1     # 카메라가 다른 PC 에 있으면 압축으로 받는다
  ~/venvs/yolo/bin/python locate_yolo.py --pose scan_workbox                            # 실시간 (s 저장, q 종료)
  ~/venvs/yolo/bin/python locate_yolo.py --pose scan_workbox --once                     # 한 번 찍고 종료
  ~/venvs/yolo/bin/python locate_yolo.py --pose scan_workbox --file results/<태그>_color.png   # 저장한 사진

--pose 가 FR5_BOX_ROI_POSE(기본 scan_limo)면 키트박스 영역 밖의 검출은 버린다.
좌표는 YOLO 박스 가운데 시선에서 잰 윗면 깊이의 점이다. 비스듬히 보면 실제 윗면 중심과 어긋날 수 있다.
구멍이 보이면 hole_xyz 도 낸다. 깊이가 없는 박스는 결과에서 빠진다.
결과: results/<태그>_yolo.json, _yolo.png
"""
import argparse
import math
import time
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw

from box_roi import BoxRoi
from camera_server_path import ensure_camera_server_on_path
from depth_analysis import median_depth
from handeye import HandEye
from live_detect import STATUS_COLOR, draw_labeled_box, find_font
from scan_store import ScanStore
from settings import VisionSettings
from taught_poses import TaughtPoses

ensure_camera_server_on_path()
from glr_camera_server.fruit_color import default_config  # noqa: E402
from glr_camera_server.geometry import Intrinsics, TcpInCamera  # noqa: E402
from glr_camera_server.pipeline import PerceptionPipeline  # noqa: E402
from glr_camera_server.yolo_detector import YoloDetector  # noqa: E402

WINDOW = "YOLO + 좌표 (q 종료, s 저장)"
HOLE_TOP_MAX_MM = 15.0   # 구멍과 윗면 중심은 이보다 가깝다


class YoloLocator:
    """컬러 + 정렬 깊이 한 장 → 과일별 로봇 좌표."""

    def __init__(self, detector, hand_eye: HandEye, tcp_xyz, tcp_rpy, verifier, policy, roi=None) -> None:
        self.roi = roi   # None 이면 화면 전체
        self.detector, self.he, self.xyz, self.rpy = detector, hand_eye, tcp_xyz, tcp_rpy
        self.verifier, self.policy = verifier, policy

    def locate(self, bgr: np.ndarray, depth: np.ndarray) -> list:
        k = self.he.k
        intrinsics = Intrinsics(k["fx"], k["fy"], k["cx"], k["cy"], bgr.shape[1])
        # TcpInCamera(None): 파이프라인의 위치를 카메라 기준 [m] 로 받는다
        pipeline = PerceptionPipeline(intrinsics, TcpInCamera(None), 0, self.detector, self.verifier, self.policy)
        out = []
        for d in pipeline.process(bgr, depth):
            if self.roi and not self.roi.contains(d.extra["box"], bgr.shape[1], bgr.shape[0]):
                continue
            hole = None
            if d.hole_visible:
                hole = self._base(d.hole_pixel, d.hole_position_m[2] * 1000.0)
            top = self._base(d.pixel, d.depth_mm)
            pixel, ring = d.extra.get("hole_px"), d.extra.get("hole_depth_mm")
            source = None if hole is None else "ring"
            # 구멍 둘레 깊이가 없거나 좌표가 윗면에서 크게 튀면 윗면 깊이로 계산한다 (12-03 포도)
            if pixel and (hole is None or math.dist(hole[:2], top[:2]) > HOLE_TOP_MAX_MM):
                hole, source = self._base(pixel, d.depth_mm), "top"
            out.append({"fruit": d.name, "status": d.status, "yolo_class": d.yolo_class,
                        "yolo_conf": round(d.confidence, 2), "color_class": d.color_class,
                        "color_ok": d.extra["color_ok"], "xyz": top, "hole_xyz": hole,
                        "hole_from": source, "hole_px": pixel and [round(float(v), 1) for v in pixel],
                        "hole_depth_mm": ring and round(ring, 1),
                        "px": [round(v, 1) for v in d.pixel], "box": list(d.extra["box"]),
                        "depth_mm": round(d.depth_mm, 1)})
        return sorted(out, key=lambda r: r["px"][0])

    def _base(self, pixel, depth_mm: float) -> list:
        p = self.he.to_base(pixel[0], pixel[1], depth_mm, self.xyz, self.rpy)
        return [round(float(v), 1) for v in p]


def draw(bgr: np.ndarray, found: list, font, roi=None) -> np.ndarray:
    img = Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
    d = ImageDraw.Draw(img)
    if roi:   # 키트박스 영역: 이 흰 테두리 밖의 검출은 버린다
        points = [(float(x), float(y)) for x, y in roi.pixels(bgr.shape[1], bgr.shape[0])]
        d.line(points + points[:1], fill=(255, 255, 255), width=3)
    for r in found:
        rgb = STATUS_COLOR[r["status"]][::-1]
        x0, y1 = r["box"][0], r["box"][3]
        name = f"{r['fruit']} {r['yolo_conf']:.2f}" + ("" if r["color_ok"] else f" / 색:{r['color_class']}")
        xyz = "({:.0f}, {:.0f}, {:.0f})".format(*r["xyz"])
        draw_labeled_box(d, r["box"], rgb, name, font)
        d.text((x0 + 4, y1 + 4), xyz, fill=rgb, font=font, stroke_width=3, stroke_fill=(0, 0, 0))
    return cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)


def report(found: list) -> None:
    if not found:
        print("(검출 없음)")
    for r in found:
        hole = "  깊이 윗면 {} / 구멍 둘레 {} mm".format(r["depth_mm"], r["hole_depth_mm"])
        hole += "" if r["hole_xyz"] is None else "  구멍 {} ({})".format(r["hole_xyz"], r["hole_from"])
        print(f"{r['fruit']:12s} {r['status']:9s} yolo {r['yolo_conf']:.2f}  xyz {r['xyz']}{hole}")


def save(store: ScanStore, tag: str, bgr, depth, found: list, shown) -> None:
    if depth is not None:
        store.save(tag, bgr, depth)
    store.write_image(tag, "yolo.png", shown)
    print("저장", store.write_json(tag, "yolo.json", found))


def run_camera(make_locator, settings: VisionSettings, store: ScanStore, once: bool) -> None:
    import rclpy
    from camera_stream import CameraStream
    font = find_font(34)
    rclpy.init()
    stream = CameraStream(settings, buffer_size=settings.locate_depth_frames)
    try:
        deadline = time.time() + settings.grab_timeout_s
        while not stream.has_frames() or len(stream.recent_depth()) < settings.locate_depth_frames:
            if time.time() > deadline:
                raise SystemExit("카메라 영상이 안 옵니다. realsense2_camera 노드와 ROS_DOMAIN_ID 를 확인하세요.")
            stream.spin_once(0.1)
        locator = make_locator(stream.color.shape[1])   # 카메라 내부값은 실제로 받은 영상 폭에 맞춘다
        last_print, processed = 0.0, None
        while True:
            stream.spin_once(0.01)
            if stream.color is processed:                # 새 영상이 없으면 다시 계산하지 않는다
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    return
                continue
            processed = stream.color
            bgr = processed.copy()
            depth = median_depth(stream.recent_depth(None if once else settings.locate_live_frames))
            found = locator.locate(bgr, depth)
            shown = draw(bgr, found, font, locator.roi)
            tag = time.strftime("live_%Y%m%d_%H%M%S")
            if once:
                report(found)
                save(store, tag, bgr, depth, found, shown)
                return
            cv2.imshow(WINDOW, cv2.resize(shown, None, fx=0.6, fy=0.6))
            if time.time() - last_print > 1.0:
                last_print = time.time()
                report(found)
            key = cv2.waitKey(1) & 0xFF
            if key == ord("q"):
                return
            if key == ord("s"):
                save(store, tag, bgr, depth, found, shown)
    finally:
        cv2.destroyAllWindows()
        stream.destroy_node()
        rclpy.shutdown()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    where = ap.add_mutually_exclusive_group(required=True)
    where.add_argument("--pose", help="찍은 자세 이름 (taught_poses.csv)")
    where.add_argument("--tcp", help="찍은 자세의 TCP 'x,y,z,rx,ry,rz' (mm, deg). 음수로 시작하면 --tcp=... 로 쓴다")
    ap.add_argument("--file", type=Path, help="저장한 <태그>_color.png (옆에 <태그>_depth.npy 필요)")
    ap.add_argument("--once", action="store_true", help="한 번 찍고 저장 후 종료")
    ap.add_argument("--weights", help="YOLO 가중치 (비우면 GLR_YOLO_MODEL 또는 기본 파일)")
    a = ap.parse_args()

    settings = VisionSettings.from_env()
    if a.pose:
        xyz, rpy = TaughtPoses(settings.pose_file).tcp(a.pose)
    else:
        values = [float(v) for v in a.tcp.split(",")]
        if len(values) != 6:
            ap.error("--tcp 는 값 6개여야 합니다")
        xyz, rpy = values[:3], values[3:]

    store = ScanStore(settings.results_dir)
    scan = None
    if a.file:
        if not a.file.name.endswith("_color.png"):
            ap.error("--file 은 <태그>_color.png 여야 합니다")
        scan = ScanStore(a.file.parent).load(a.file.name[:-len("_color.png")])
    cfg = default_config()
    roi = BoxRoi.parse(settings.box_roi) if a.pose == settings.box_roi_pose else None
    detector = YoloDetector(a.weights or str(settings.yolo_weights), settings.yolo_conf)

    def make_locator(width: int) -> YoloLocator:
        return YoloLocator(detector, HandEye.load(settings.handeye_path, width=width), xyz, rpy,
                           cfg.verifier(), cfg.policy(), roi)

    if scan:
        locator = make_locator(scan.color.shape[1])
        found = locator.locate(scan.color, scan.depth)
        report(found)
        save(store, scan.tag, scan.color, None, found, draw(scan.color, found, find_font(34), locator.roi))
    else:
        run_camera(make_locator, settings, store, a.once)


if __name__ == "__main__":
    main()
