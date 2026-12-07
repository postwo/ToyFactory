"""중간에 멈춘 키팅의 이어 하기 판단 (실물 없음)."""
import sys
from pathlib import Path

KIT = Path(__file__).resolve().parents[1] / "kitting"
sys.path.insert(0, str(KIT))
sys.path.insert(0, str(KIT.parent))

import process_launcher as L  # noqa: E402
import progress as PG  # noqa: E402
import run_kitting as R  # noqa: E402


def test_remaining_keeps_order_and_slots(tmp_path):
    f = tmp_path / "progress.json"
    PG.begin(f, 2, ["a", "b", "c"], [3, 1, 2], "t1", 100.0)
    PG.placed(f, "a", 110.0)
    data = PG.load(f)
    assert PG.remaining(data) == [("b", 1), ("c", 2)] and PG.done_slots(data) == [("a", 3)]
    assert PG.refusal(data, "t1", 120.0) is None
    assert "카드" in PG.refusal(data, "t2", 120.0)
    assert "2시간" in PG.refusal(data, "t1", 110.0 + PG.MAX_AGE_S + 1)
    PG.placed(f, "b", 111.0)
    PG.placed(f, "c", 112.0)
    assert "끝난" in PG.refusal(PG.load(f), "t1", 113.0)
    PG.clear(f)
    assert "기록이 없습니다" in PG.refusal(PG.load(f), "t1", 113.0)


def test_transit_only_on_the_joint_line():
    a, b = [0.0, -100.0, -50.0], [-40.0, -120.0, -30.0]
    assert R.on_transit([-20.0, -110.0, -40.0], a, b)
    assert not R.on_transit([-20.0, -104.0, -40.0], a, b)
    assert not R.on_transit([20.0, -90.0, -60.0], a, b)          # 선분 밖


def test_launcher_resume_command_runs_pipeline_with_resume():
    spawned = []
    launcher = L.ProcessLauncher(lambda args: spawned.append(args), [], confirm=True, say=lambda m: None, with_skewer=True)
    launcher.command("RESUME_RUN")
    assert spawned[0][1].endswith("kitting_skewer.py") and spawned[0][-1] == "--resume"
