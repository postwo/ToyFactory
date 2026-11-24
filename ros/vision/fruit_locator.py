"""스캔 사진 속 과일(과 구멍)을 로봇 좌표(작업 좌표계 0, mm)로 바꾼다.

사진은 팔이 저장된 자세(taught_poses.csv)에 있을 때 찍은 것이다. 사진 속 점 + 깊이 + 그때의 TCP 자세 + 손-눈 보정으로
로봇 좌표를 구한다. 읽기(ScanStore)·자세(TaughtPoses)·보정(HandEye)·검출 함수는 밖에서 받는다(시험에서는 가짜로 바꿀 수 있다).
"""
from typing import Callable, Dict, Optional

import numpy as np

from camera_server_path import ensure_camera_server_on_path
from handeye import HandEye
from scan_store import ScanStore
from settings import VisionSettings
from taught_poses import TaughtPoses

ensure_camera_server_on_path()
from glr_camera_server.color_detector import BASE_WIDTH, detect, detect_with_holes, ring_depth_mm  # noqa: E402

HOLE_FREE_FRUIT = "red"   # 빨강은 구멍이 어두운 고무 마개 안에 있어서 구멍 판정을 아직 못 한다


class FruitLocator:
    def __init__(self, settings: VisionSettings, store: Optional[ScanStore] = None, poses: Optional[TaughtPoses] = None,
                 hand_eye_for_width: Optional[Callable[[int], HandEye]] = None) -> None:
        self.settings = settings
        self.store = store or ScanStore(settings.results_dir)
        self.poses = poses or TaughtPoses(settings.pose_file)
        self._hand_eye_for_width = hand_eye_for_width or (lambda width: HandEye.load(settings.handeye_path, width=width))

    def _plausible_height(self, z: float) -> bool:
        """틀 밖 흰 물체 같은 오검출을 거른다: 바닥 근처~과일 높이 안인가."""
        s = self.settings
        return s.floor_z - 30 < z < s.floor_z + s.max_fruit_top

    def locate(self, pose: str, tag: Optional[str] = None) -> Dict[str, np.ndarray]:
        """과일 이름 -> 로봇 좌표 [x, y, z] mm. pose 는 사진을 찍은 자세 이름, tag 는 사진 파일 이름(기본 pose)."""
        scan = self.store.load(tag or pose)
        hand_eye = self._hand_eye_for_width(scan.color.shape[1])
        xyz, rpy = self.poses.tcp(pose)
        out = {}
        for fruit, blob in detect(scan.color, scan.depth).items():
            if blob.depth_mm == blob.depth_mm:  # nan 제외
                p = hand_eye.to_base(blob.cx, blob.cy, blob.depth_mm, xyz, rpy)
                if self._plausible_height(p[2]):
                    out[fruit] = p
        return out

    def locate_holes(self, pose: str, tag: Optional[str] = None) -> dict:
        """구멍이 위를 향한 과일의 구멍 중심과 과일 중심 대비 어긋남(offset_xy_mm). 빨강은 제외."""
        scan = self.store.load(tag or pose)
        hand_eye = self._hand_eye_for_width(scan.color.shape[1])
        xyz, rpy = self.poses.tcp(pose)
        scale = scan.color.shape[1] / BASE_WIDTH
        out = {}
        for fruit, (blob, hole) in detect_with_holes(scan.color, scan.depth).items():
            if fruit == HOLE_FREE_FRUIT:
                continue
            if not hole.visible:
                out[fruit] = {"hole_up": False}
                continue
            if blob.depth_mm != blob.depth_mm:
                out[fruit] = {"hole_up": True, "error": "과일 깊이를 못 잼"}
                continue
            d_ring = ring_depth_mm(scan.depth, hole.cx, hole.cy, hole.area, scale)
            if d_ring != d_ring:
                out[fruit] = {"hole_up": True, "error": "구멍 둘레 깊이를 못 잼"}
                continue
            fruit_p = hand_eye.to_base(blob.cx, blob.cy, blob.depth_mm, xyz, rpy)
            hole_p = hand_eye.to_base(hole.cx, hole.cy, d_ring, xyz, rpy)
            entry = {"hole_up": True,
                     "fruit_center": fruit_p.tolist(), "hole_center": hole_p.tolist(),
                     "offset_xy_mm": [float(hole_p[0] - fruit_p[0]), float(hole_p[1] - fruit_p[1])],
                     "hole_pixel": [hole.cx, hole.cy], "hole_ratio": hole.ratio, "ring_depth_mm": d_ring,
                     "fruit_depth_mm": blob.depth_mm}
            if not self._plausible_height(hole_p[2]):
                entry["warning"] = f"구멍 높이 z {hole_p[2]:.0f} mm 가 과일 범위 밖 (깊이 오검출 의심)"
            out[fruit] = entry
        return out
