"""손-눈 보정값(카메라가 손목에 붙은 방식)과 사진 위치 → 로봇 좌표 변환.

보정값은 손목(TCP) 기준 상수 두 개다.
  R_tc : 카메라 좌표 → TCP 좌표 회전
  t_c  : TCP 에서 본 카메라 위치 [mm]
그리고 카메라 내부값(fx, fy, cx, cy). 파일(ros/vision/handeye.json)에서 읽는다.

로봇 자세는 FR5 와 같은 (x, y, z, rx, ry, rz) 이고 각도는 도(deg), 고정축 X→Y→Z 순서 회전이다
(R = Rz·Ry·Rx). 카메라를 손목에서 건드리면 이 값은 다시 구해야 한다.
"""
import json
from pathlib import Path

import numpy as np

DEFAULT_PATH = Path(__file__).resolve().parent / "handeye.json"


def rpy_to_matrix(rx: float, ry: float, rz: float) -> np.ndarray:
    ax, ay, az = np.radians([rx, ry, rz])
    cx_, sx = np.cos(ax), np.sin(ax)
    cy_, sy = np.cos(ay), np.sin(ay)
    cz_, sz = np.cos(az), np.sin(az)
    rx_m = np.array([[1, 0, 0], [0, cx_, -sx], [0, sx, cx_]])
    ry_m = np.array([[cy_, 0, sy], [0, 1, 0], [-sy, 0, cy_]])
    rz_m = np.array([[cz_, -sz, 0], [sz, cz_, 0], [0, 0, 1]])
    return rz_m @ ry_m @ rx_m


class HandEye:
    def __init__(self, r_tc: np.ndarray, t_c: np.ndarray, intrinsics: dict):
        self.r_tc, self.t_c, self.k = np.asarray(r_tc, float), np.asarray(t_c, float), intrinsics

    @classmethod
    def load(cls, path: Path = DEFAULT_PATH, width: int = None) -> "HandEye":
        """width 를 주면 그 폭의 사진에 맞는 카메라 내부값(intrinsics_by_width)을 쓴다."""
        d = json.loads(Path(path).read_text())
        k = d["intrinsics"]
        if width is not None and str(width) in d.get("intrinsics_by_width", {}):
            k = d["intrinsics_by_width"][str(width)]
        elif width is not None and width != d.get("intrinsics_width", width):
            raise ValueError(f"폭 {width} 의 카메라 내부값이 없습니다. update_intrinsics.py 로 추가하세요.")
        return cls(np.array(d["R_tc"]), np.array(d["t_c"]), k)

    def save(self, path: Path = DEFAULT_PATH, note: str = "") -> None:
        path = Path(path)
        old = json.loads(path.read_text()) if path.exists() else {}
        out = {"note": note, "R_tc": self.r_tc.tolist(), "t_c": self.t_c.tolist(), "intrinsics": self.k,
               "intrinsics_width": 848}
        if "intrinsics_by_width" in old:  # 다른 해상도의 내부값은 그대로 둔다
            out["intrinsics_by_width"] = old["intrinsics_by_width"]
        path.write_text(json.dumps(out, indent=1))

    @staticmethod
    def record_intrinsics(path: Path, width: int, k: dict) -> None:
        """다른 해상도의 내부값(fx, fy, cx, cy)을 intrinsics_by_width 에 추가한다. R_tc, t_c 는 해상도와 무관해 건드리지 않는다."""
        path = Path(path)
        d = json.loads(path.read_text())
        d.setdefault("intrinsics_by_width", {})[str(width)] = k
        path.write_text(json.dumps(d, indent=1))

    def camera_point(self, u: float, v: float, depth_mm: float) -> np.ndarray:
        return depth_mm * np.array([(u - self.k["cx"]) / self.k["fx"], (v - self.k["cy"]) / self.k["fy"], 1.0])

    def to_base(self, u: float, v: float, depth_mm: float, tcp_xyz, tcp_rpy) -> np.ndarray:
        """사진의 한 점(u, v, 깊이)을, 그 사진을 찍을 때의 TCP 자세로 로봇 좌표 [mm]로 바꾼다."""
        r_bt = rpy_to_matrix(*tcp_rpy)
        cam_pos = np.asarray(tcp_xyz, float) + r_bt @ self.t_c
        return cam_pos + r_bt @ self.r_tc @ self.camera_point(u, v, depth_mm)
