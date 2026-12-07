"""머리줄 자세 버튼이 중간에 멈춘 여러 자리에서 돌아오는 길 (실물 없음)."""
import sys
from pathlib import Path

KIT = Path(__file__).resolve().parents[1] / "kitting"
sys.path.insert(0, str(KIT))
sys.path.insert(0, str(KIT.parent))

import goto_kitbox as G  # noqa: E402
import run_kitting as R  # noqa: E402
from taught_poses import TaughtPoses  # noqa: E402

POSES = TaughtPoses(KIT.parents[1] / "manipulator" / "taught_poses.csv")
J = [27.6, -121.4, -91.1, -57.4, 90.0, -28.2]


def names(route):
    return [c[0] if c[0] == "nudge_tool" else c[2] for c in route]


def route(monkeypatch, joints, xyz, rpy, target=G.KIT, grip=(True, 100), reach=True):
    monkeypatch.setattr(R.P, "read_joints", lambda: joints)
    monkeypatch.setattr(R, "gripper_info", lambda: grip)
    monkeypatch.setattr(R, "kit_slots", lambda: [])
    monkeypatch.setattr(R, "reachable_pose", lambda *a: reach if isinstance(reach, bool) else a[2] <= reach)
    return G.other_route(xyz, rpy, target, POSES)


def test_card_pose_uses_card_route(monkeypatch):
    xyz, rpy = POSES.tcp("card")
    assert names(route(monkeypatch, POSES.joints("card"), list(xyz), list(rpy))) == ["nudge_tool", "scan_workbox_r", "scan_kitbox_r"]


def test_tilted_above_kitbox_lifts_as_high_as_reachable(monkeypatch):
    got = route(monkeypatch, [-45.2, -149.8, -19.8, -92.6, 88.7, 43.0], [553.4, -711.5, 191.1], [-173.5, 4.3, -178.0], reach=220.0)
    assert names(got) == ["nudge_tool", "scan_kitbox_r"] and "--az=220.0" in got[0]


def test_front_low_vertical_lifts_first(monkeypatch):
    got = route(monkeypatch, J, [630.0, 290.0, 40.0], [180.0, 0.0, -34.0])
    assert names(got) == ["nudge_tool", "scan_workbox_r", "scan_kitbox_r"]


def test_still_refuses_where_a_straight_way_could_hit(monkeypatch):
    assert route(monkeypatch, [150.0, -100.0, -90.0, -80.0, 90.0, 0.0], [300.0, -300.0, 100.0], [180.0, 0.0, 0.0]) is None   # 카드 쪽 팔 방향
    assert route(monkeypatch, J, [630.0, 290.0, 40.0], [140.0, 0.0, -34.0]) is None                                        # 많이 기울어짐
    assert route(monkeypatch, J, [630.0, 290.0, 40.0], [180.0, 0.0, -34.0], reach=False) is None                           # 낮은데 올릴 수 없음
