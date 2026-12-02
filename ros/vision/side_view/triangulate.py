#!/usr/bin/env python3
"""손목 D435 의 여러 자세에서 본 같은 점(꼬챙이 끝)을 삼각 측량해 로봇 좌표를 구한다. 로봇에 접속하지 않는다.

깊이 영상을 쓰지 않는다(가는 막대는 깊이가 안 잡힌다). 손-눈 보정값의 오차는 결과에 그대로 남는다.

  python3 triangulate.py views.yaml
views.yaml:  views: [{tcp: [x,y,z,rx,ry,rz], pixel: [u,v]}, ...]
"""
import sys
from pathlib import Path

import numpy as np
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from handeye import HandEye  # noqa: E402
from settings import VisionSettings  # noqa: E402


def ray(hand_eye: HandEye, pose, pixel):
    """(원점, 단위 방향): 이 자세에서 pixel 을 지나는 시선 [로봇 좌표 mm]."""
    near, far = (np.array(hand_eye.to_base(pixel[0], pixel[1], depth, pose[:3], pose[3:])) for depth in (100.0, 600.0))
    return near, (far - near) / np.linalg.norm(far - near)


def intersect(rays):
    """시선들까지의 거리 제곱합이 가장 작은 점과, 각 시선까지의 거리."""
    if len(rays) < 2:
        raise ValueError("시선은 2개 이상이어야 한다")
    projectors = [np.eye(3) - np.outer(d, d) for _, d in rays]
    system = sum(projectors)
    if np.linalg.cond(system) > 1e4:
        raise ValueError("시선들이 거의 평행하다: 더 옆으로 옮겨서 다시 찍는다")
    point = np.linalg.solve(system, sum(p @ o for p, (o, _) in zip(projectors, rays)))
    return point, [float(np.linalg.norm(p @ (point - o))) for p, (o, _) in zip(projectors, rays)]


def main() -> None:
    views = yaml.safe_load(Path(sys.argv[1]).read_text(encoding="utf-8"))["views"]
    settings = VisionSettings.from_env()
    hand_eye = HandEye.load(settings.handeye_path, width=1280)
    point, gaps = intersect([ray(hand_eye, view["tcp"], view["pixel"]) for view in views])
    print(f"점 x {point[0]:.2f} y {point[1]:.2f} z {point[2]:.2f}")
    print("시선까지 거리 [mm]:", [round(g, 2) for g in gaps])


if __name__ == "__main__":
    main()
