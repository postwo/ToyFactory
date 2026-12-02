#!/usr/bin/env python3
"""작업박스를 내려다보고 재료의 종류·위치를 토픽으로 발행한다 (Unity 가 받아 작업박스 위에 재료를 놓는다).

팔은 scan_workbox_r 에 있어야 한다 (이 도구는 팔을 움직이지 않는다). realsense2_camera 노드가 켜져 있어야 한다.

위치는 집기(pick_item.py)와 같은 방법으로 구한다 (2026-11-30 에 hover 에서 사람이 눈으로 맞춰 확인한 값과 맞춘다).
  (계산은 workbox_vision.py. live_workbox.py 화면과 같다. 깊이 구멍 메우기와 최소 덩어리 넓이 500 으로 오렌지도 잡는다.)
  1. box_correct 로 카메라 기울기·높이를 바닥으로 바로잡는다 (벽 맞춤은 쓰지 않는다. pick_item 기본과 같다).
  2. find_items.detect 로 재료 덩어리·종류를 찾고, 구멍이 보이면 구멍 픽셀(안 보이면 덩어리 중심)의 시선이
     "바닥 + 재료 높이(규격표, 중심이면 절반)" 평면과 만나는 점을 위치로 한다 (pick_item.scan_find 와 같다).
  3. 거기에 사람이 맞춘 보정 OFFSET_FIT 를 더한다. 이 보정은 박스 자리가 바뀌면 다시 구해야 한다.
     (kitting/pick_offset_samples.json. x 는 위치의 일차식으로 잔차 1.2 mm, y 는 일차식이 안 맞아 상수 +2 mm 로 두었다:
      y 는 재료마다 최대 약 6 mm 어긋날 수 있다.)
  색이 애매한 덩어리(uncertain)도 1등이 확실하면(pick_item.accept_unsure) 그 재료로 보고 status 를 unsure 로 한다.

발행 (std_msgs/String, JSON, 마지막 값을 붙들어 둔다 = transient_local):
  /perception/workbox_items
  {"stamp": 1234.568, "pose": "scan_workbox_r", "frame": "fr5_base_mm", "count": 2,
   "correction": {"tilt_deg": 0.8, "dz_mm": -19.5, "offset_model": "2026-11-30"},
   "items": [{"id": 0, "fruit": "grape", "status": "ok", "x": 560.3, "y": -3.2, "z": -53.0,
              "height_mm": 33.0, "hole_visible": true, "x_scan": 557.3, "y_scan": 0.8}, ...]}
  - x, y: 재료 구멍(안 보이면 덩어리 중심) 위치. FR5 작업 좌표계 0, mm. 보정을 더한 값이다.
  - x_scan, y_scan: 보정(OFFSET_FIT)을 더하기 전 값 (pick_item 계획이 출력하는 xy 와 같다).
  - z: 재료 윗면 높이 (바닥 + 규격표 높이).
  - fruit: 영어 ID (FruitCatalog). 종류를 못 정하면 '' 이고 status 가 uncertain.

서비스: /perception/scan_workspace (std_srvs/Trigger) 를 부르면 다시 찍어 발행한다. 시작할 때도 한 번 찍는다.

  ros2 service call /perception/scan_workspace std_srvs/srv/Trigger
  PYTHONNOUSERSITE=1 python3 kitting/publish_workbox.py [--pose scan_workbox_r] [--no-initial]
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import List, Tuple

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import workbox_vision as W  # noqa: E402

TOPIC = "/perception/workbox_items"
SERVICE = "/perception/scan_workspace"
POSE = W.POSE
FRAME = W.FRAME

# 인식·위치 계산·보정은 workbox_vision.py (live_workbox.py 화면과 같은 계산)
apply_offset = W.apply_offset
item_entries = W.item_entries
OFFSET_FIT = W.OFFSET_FIT


def workbox_json(entries: List[dict], pose: str, stamp_s: float, correction: dict | None = None) -> str:
    corr = dict(correction or {}, offset_model=OFFSET_FIT["model"])
    return json.dumps({"stamp": round(stamp_s, 3), "pose": pose, "frame": FRAME, "count": len(entries),
                       "correction": corr, "items": entries}, ensure_ascii=False)


def scan_once(stream, pose: str, count: int) -> Tuple[List[dict], dict]:
    """카메라 스트림에서 깊이 count 장의 중앙값과 컬러 한 장을 받아 재료를 찾는다 (pick_item 의 scan 과 같은 처리)."""
    from settings import VisionSettings
    import find_items as F
    settings = VisionSettings.from_env()
    ds = np.stack(stream.collect_depth(count)).astype(float)
    ds[ds == 0] = np.nan
    with np.errstate(all="ignore"):
        depth = np.nan_to_num(np.nanmedian(ds, 0)).astype(np.uint16)
    color, depth = F.to_working_size(stream.color.copy(), depth, (settings.color_width, settings.color_height))
    return W.analyze(color, depth, pose)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pose", default=POSE, help="찍는 자세 이름 (taught_poses.csv)")
    ap.add_argument("--frames", type=int, default=15, help="깊이 중앙값에 쓸 프레임 수")
    ap.add_argument("--no-initial", action="store_true", help="시작할 때 찍지 않고 서비스 요청을 기다린다")
    a = ap.parse_args()

    import rclpy
    from camera_stream import CameraStream
    from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
    from settings import VisionSettings
    from std_msgs.msg import String
    from std_srvs.srv import Trigger

    rclpy.init()
    s = CameraStream(VisionSettings.from_env())
    latched = QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.TRANSIENT_LOCAL)
    pub = s.create_publisher(String, TOPIC, latched)
    requested = [not a.no_initial]

    def on_request(_req, resp):      # 찍는 일은 메인 루프에서 한다 (콜백 안에서 spin 하지 않는다)
        requested[0] = True
        resp.success, resp.message = True, "스캔 요청을 받았습니다. 끝나면 " + TOPIC + " 로 발행합니다."
        return resp

    s.create_service(Trigger, SERVICE, on_request)
    print(f"준비됨: {SERVICE} 를 부르면 {a.pose} 에서 찍어 {TOPIC} 로 발행합니다.")
    try:
        deadline = time.time() + 10
        while not s.has_frames():
            if time.time() > deadline:
                raise SystemExit("카메라 영상이 안 옵니다. realsense2_camera 노드와 ROS_DOMAIN_ID 를 확인하세요.")
            s.spin_once(0.1)
        while rclpy.ok():
            if requested[0]:
                requested[0] = False
                try:
                    entries, corr = scan_once(s, a.pose, a.frames)
                except (RuntimeError, TimeoutError) as e:      # 골판지가 안 보임·프레임 못 받음: 발행하지 않고 다음 요청을 기다린다
                    print("스캔 실패:", e)
                    continue
                pub.publish(String(data=workbox_json(entries, a.pose, s.get_clock().now().nanoseconds / 1e9, corr)))
                print(f"발행: 재료 {len(entries)}개 " + ", ".join(f"#{e['id']} {e['fruit'] or '?'}({e['x']},{e['y']})" for e in entries))
            s.spin_once(0.1)
    except KeyboardInterrupt:
        pass
    finally:
        s.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
