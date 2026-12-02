"""2026-12-02: 조립 쪽(J1 < -100°)에서 시작하면 벽을 피해 via_wall_assemble → via_wall_kitbox → scan_kitbox_r 로 온다."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent)); sys.path.insert(0, str(HERE.parent / "kitting"))

from taught_poses import TaughtPoses  # noqa: E402

POSES = HERE.parents[1] / "manipulator" / "taught_poses.csv"


def poses():
    return TaughtPoses(POSES)


def test_route_is_the_one_checked_on_11_28():
    import run_kitting as R
    assert R.WALL_ROUTE == ("via_wall_assemble", "via_wall_kitbox", "scan_kitbox_r")
    for name in R.WALL_ROUTE:
        poses().joints(name)        # 세 자세가 모두 가르쳐져 있다


def test_near_a_taught_assembly_pose_routes():
    import run_kitting as R
    j = poses().joints("scan_limo")
    assert R.assembly_side_pose(j, poses()) is not None
    nudged = [j[0] + 8, j[1] - 9, *j[2:]]                 # 손으로 조금 옮긴 정도 (관절마다 10° 안)
    assert R.assembly_side_pose(nudged, poses()) is not None


def test_far_from_every_taught_pose_does_not_route():
    import run_kitting as R
    j = poses().joints("scan_limo")
    assert R.assembly_side_pose([j[0], j[1] + 40, *j[2:]], poses()) is None


def test_kitbox_side_is_not_assembly_side():
    import run_kitting as R
    for name in ("scan_kitbox_r", "scan_workbox_r", "via_wall_kitbox"):
        assert R.assembly_side_pose(poses().joints(name), poses()) is None


def test_picks_the_closest_pose_name():
    import run_kitting as R
    assert R.assembly_side_pose(poses().joints("via_wall_assemble"), poses()) == "via_wall_assemble"


# ---- 카드 읽기 중에 멈춘 자리 (2026-12-02) ----
CARD_XYZ, CARD_RPY = [582.8, -208.5, 41.4], [-171.1, -6.0, -84.2]


def test_card_area_covers_card_pose_up_to_lift_height():
    import run_kitting as R
    assert R.card_area(CARD_XYZ, CARD_RPY, CARD_XYZ, CARD_RPY)                            # 이번에 멈춘 자리
    assert R.card_area([590.0, -200.0, 120.0], CARD_RPY, CARD_XYZ, CARD_RPY)              # 올라가는 중간
    assert R.card_area([582.8, -208.5, R.CARD_ABOVE_Z], CARD_RPY, CARD_XYZ, CARD_RPY)     # card 자세 위


def test_card_area_rejects_other_places():
    import run_kitting as R
    assert not R.card_area([640.0, -208.5, 41.4], CARD_RPY, CARD_XYZ, CARD_RPY)           # 옆으로 57 mm
    assert not R.card_area([582.8, -208.5, 260.0], CARD_RPY, CARD_XYZ, CARD_RPY)          # 너무 높음
    assert not R.card_area([582.8, -208.5, 20.0], CARD_RPY, CARD_XYZ, CARD_RPY)           # card 자세보다 낮음
    assert not R.card_area(CARD_XYZ, [-171.1, -6.0, -60.0], CARD_XYZ, CARD_RPY)           # 손으로 비틀어 놓음


def test_card_area_handles_angle_wrap():
    import run_kitting as R
    assert R.card_area(CARD_XYZ, [178.5, -6.0, -84.2], CARD_XYZ, [-179.5, -6.0, -84.2])   # rx 가 ±180 을 넘나듦
