"""중간에 멈춘 자리에서 시작 자세로 돌아오는 아는 길 (실물 없음)."""
import sys
from pathlib import Path

KIT = Path(__file__).resolve().parents[1] / "kitting"
sys.path.insert(0, str(KIT))
sys.path.insert(0, str(KIT.parent))

import run_kitting as R  # noqa: E402
from settings import VisionSettings  # noqa: E402
from taught_poses import TaughtPoses  # noqa: E402

POSES = TaughtPoses(KIT.parents[1] / "manipulator" / "taught_poses.csv")
SLOTS = [(562.8, -684.5), (556.7, -558.1)]
AWAY = [90.0, -60.0, -60.0, -90.0, 90.0, 0.0]


def names(route):
    return [c[0] if c[0] == "nudge_tool" else c[2] for c in route]


def between(a, b, k=0.5):
    return [x + (y - x) * k for x, y in zip(POSES.joints(a), POSES.joints(b))]


def test_stopped_while_picking_goes_up_then_to_workbox():
    assert names(R.known_route(AWAY, [633.1, 25.7, 139.7], [-179.84, 0.04, -109.29], POSES, SLOTS)) == ["nudge_tool", "scan_workbox_r"]


def test_stopped_inside_a_slot_lifts_straight_up():
    route = R.known_route(AWAY, [560.0, -560.0, 20.0], [180.0, 0.0, -178.7], POSES, SLOTS)
    assert names(route) == ["nudge_tool", "scan_kitbox_r"] and "--ax=560.0" in route[0] and "--az=150.0" in route[0]


def test_stopped_on_the_wall_route_continues():
    xyz, rpy = [100.0, -400.0, 350.0], [-170.0, 5.0, 100.0]
    assert names(R.known_route(between("via_wall_assemble", "via_wall_kitbox"), xyz, rpy, POSES, SLOTS)) == ["via_wall_kitbox", "scan_kitbox_r"]


def test_unknown_place_does_not_move():
    assert R.known_route(AWAY, [100.0, 300.0, 400.0], [-150.0, 20.0, 0.0], POSES, SLOTS) is None
    assert R.known_route(AWAY, [400.0, -560.0, 20.0], [180.0, 0.0, -178.7], POSES, SLOTS) is None       # 칸에서 멂
    assert R.known_route(AWAY, [560.0, -560.0, 20.0], [160.0, 0.0, -178.7], POSES, SLOTS) is None       # 기울어짐
