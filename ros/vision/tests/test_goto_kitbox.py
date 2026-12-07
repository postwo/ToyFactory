"""임시 키트박스 자세 이동: 시작해도 되는 자세와 실행기 명령 (로봇 없이)."""
import sys
from pathlib import Path

import pytest

VISION = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(VISION / "kitting"))
sys.path.insert(0, str(VISION))
import arm  # noqa: E402
import goto_kitbox as G  # noqa: E402
import process_launcher as L  # noqa: E402

WORK = ([803.8, -92.4, 324.9], [-165.9, 10.4, -109.3])
KIT = ([486.5, -711.5, 431.5], [-152.5, 15.5, -174.2])


def names(steps):
    return [s[2] if s[0] == "pose_tool" else s[0] for s in steps]


def test_plan_from_known_places():
    assert G.plan(*WORK, WORK, KIT) == []
    assert names(G.plan(*KIT, WORK, KIT)) == ["scan_workbox_r"]
    low = G.plan([726.9, 75.3, 18.0], [-179.9, 0.0, -109.3], WORK, KIT)
    assert names(low) == ["nudge_tool", "scan_workbox_r"] and "--az=250.0" in low[0]
    # 2026-12-04: scan_workbox_r 로 가다 비상정지로 멈춘 자리
    assert names(G.plan([737.7, -142.3, 284.8], [-166.0, 3.7, -100.5], WORK, KIT)) == ["scan_workbox_r"]


@pytest.mark.parametrize("xyz, rpy", [
    ([520.0, -600.0, 100.0], [-179.9, 0.0, -109.3]),     # 키트박스·벽 쪽
    ([700.0, 0.0, 100.0], [-150.0, 10.0, -109.3]),       # 많이 기울었음
    ([737.7, -142.3, 200.0], [-166.0, 3.7, -100.5]),     # 기울었는데 낮음
    ([737.7, -142.3, 284.8], [-150.0, 3.7, -100.5]),     # scan_workbox_r 보다 더 기울었음
    ([700.0, 0.0, 500.0], [-179.9, 0.0, -109.3]),        # 아는 높이보다 위
])
def test_plan_refuses_unknown_places(xyz, rpy):
    with pytest.raises(arm.Stop):
        G.plan(xyz, rpy, WORK, KIT)


def test_launcher_runs_the_move_and_refuses_while_estop():
    spawned, events = [], []

    class Child:
        result = None

        def poll(self):
            return None

        def interrupt(self):
            pass

    def spawn(args):
        spawned.append(args)
        return Child()

    launcher = L.ProcessLauncher(spawn, [], confirm=True, say=lambda s: None, notify=events.append, with_skewer=True)
    launcher.set_estop(True)
    launcher.command("GOTO_KITBOX")
    assert spawned == [] and events[-1]["stop_code"] == "ESTOP_ACTIVE"
    launcher.set_estop(False)
    launcher.command("GOTO_KITBOX")
    launcher.command("START")                            # 이동 중에는 받지 않는다
    assert len(spawned) == 1 and spawned[0][1].endswith("goto_kitbox.py") and spawned[0][-1] == "--confirm-motion"


def test_plan_to_scan_kitbox():
    assert G.plan_to_kit(*KIT, WORK, KIT) == []
    assert names(G.plan_to_kit(*WORK, WORK, KIT)) == ["scan_kitbox_r"]
    low = ([700.0, 0.0, 150.0], [180.0, 0.0, -90.0])
    assert names(G.plan_to_kit(*low, WORK, KIT)) == ["nudge_tool", "scan_workbox_r", "scan_kitbox_r"]
    with pytest.raises(arm.Stop):
        G.plan_to_kit([-680.0, -270.0, 200.0], [180.0, 0.0, 90.0], WORK, KIT)


def test_launcher_runs_goto_scan_kitbox():
    spawned = []
    launcher = L.ProcessLauncher(lambda args: spawned.append(args), [], confirm=True, say=lambda s: None, with_skewer=True)
    launcher.command("GOTO_SCAN_KITBOX")
    assert spawned[0][1].endswith("goto_kitbox.py") and spawned[0][2:] == ["--to", "kitbox", "--confirm-motion"]

