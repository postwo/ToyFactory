"""픽셀+깊이 → 카메라 기준 3D, 그리고 '물체 − TCP' 상대 위치 (순수 numpy).

카메라 광학 프레임: x 오른쪽, y 아래, z 앞. 단위는 모두 m (깊이만 입력이 mm).
TCP 위치는 손-눈 보정(handeye.json 의 R_tc, t_c)에서 한 번만 정한다. 카메라와 TCP 는 같이 움직이니 카메라 축으로 본
TCP 위치는 항상 같다:  p_tcp_in_cam = -R_tcᵀ · t_c   (R_tc: 카메라→TCP 회전, t_c: TCP 에서 본 카메라 위치 [mm]).
"""
import json
from pathlib import Path

import numpy as np


class Intrinsics:
    def __init__(self, fx: float, fy: float, cx: float, cy: float, width: int) -> None:
        self.fx, self.fy, self.cx, self.cy, self.width = fx, fy, cx, cy, width

    @classmethod
    def from_camera_info_k(cls, k, width: int) -> 'Intrinsics':
        return cls(k[0], k[4], k[2], k[5], width)

    def scaled(self, new_width: int) -> 'Intrinsics':
        """영상을 new_width 로 줄였을 때의 내부값."""
        r = new_width / self.width
        return Intrinsics(self.fx * r, self.fy * r, self.cx * r, self.cy * r, new_width)

    def point(self, u: float, v: float, depth_mm: float) -> np.ndarray:
        """픽셀 (u, v) 와 깊이 [mm] → 카메라 기준 3D [m]."""
        z = depth_mm / 1000.0
        return np.array([(u - self.cx) / self.fx * z, (v - self.cy) / self.fy * z, z])


class TcpInCamera:
    """카메라 축으로 본 TCP 위치. 보정 파일이 없으면 None 으로 두고 카메라 원점 기준을 그대로 쓴다."""

    def __init__(self, p_tcp_cam_m: np.ndarray | None) -> None:
        self.p = p_tcp_cam_m

    @property
    def available(self) -> bool:
        return self.p is not None

    @classmethod
    def from_handeye(cls, path: str | Path) -> 'TcpInCamera':
        p = Path(path)
        if not p.is_file():
            return cls(None)
        d = json.loads(p.read_text())
        r_tc, t_c = np.array(d['R_tc'], float), np.array(d['t_c'], float)
        return cls(-(r_tc.T @ t_c) / 1000.0)

    def relative(self, p_cam_m: np.ndarray) -> np.ndarray:
        return p_cam_m if self.p is None else p_cam_m - self.p
