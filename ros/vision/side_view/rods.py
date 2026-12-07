"""손목 D435 컬러 영상으로 꼬챙이 끝을 자동으로 찾고 삼각 측량한다. 팔을 옮기는 함수는 밖에서 받는다."""
from typing import Callable, Sequence

import numpy as np

from handeye import HandEye, rpy_to_matrix
from rod_session import find_end

import triangulate

ROD_DOWN_MM = 60.0  # 화면에서 막대 방향을 구할 때 끝에서 이만큼 아래 점을 쓴다


def project(hand_eye: HandEye, point, tcp: Sequence[float]) -> np.ndarray:
    """로봇 좌표 점이 TCP 자세 tcp(x,y,z,rx,ry,rz)의 D435 화면에서 보이는 픽셀."""
    camera = hand_eye.r_tc.T @ (rpy_to_matrix(*tcp[3:]).T @ (np.asarray(point, float) - np.asarray(tcp[:3], float))
                                - hand_eye.t_c)
    k = hand_eye.k
    return np.array([k["fx"] * camera[0] / camera[2] + k["cx"], k["fy"] * camera[1] / camera[2] + k["cy"]])


def measure_tip(hand_eye: HandEye, view_tcp, offsets, expected_tip, move: Callable, capture: Callable,
                gap_max_mm: float) -> np.ndarray:
    """view_tcp 에서 offsets 만큼 옮겨 가며 찍어 끝 좌표를 구한다. expected_tip 근처에서만 찾는다."""
    views = []
    below = np.asarray(expected_tip, float) - [0.0, 0.0, ROD_DOWN_MM]
    for dx, dy in offsets:
        tcp = [view_tcp[0] + dx, view_tcp[1] + dy, *view_tcp[2:]]
        move(tcp)
        image = capture()
        hint = project(hand_eye, expected_tip, tcp)
        pixel = find_end(image, tuple(int(v) for v in hint.round()), tuple(hint - project(hand_eye, below, tcp)))
        views.append((tcp, pixel))
    point, gaps = triangulate.intersect([triangulate.ray(hand_eye, tcp, pixel) for tcp, pixel in views])
    if max(gaps) > gap_max_mm:
        raise RuntimeError(f"막대 끝 측정이 서로 어긋납니다: {[round(g, 1) for g in gaps]} mm")
    return point
