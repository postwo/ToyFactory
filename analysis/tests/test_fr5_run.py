"""fr5_run: 실행 시작·기록·종료와 읽기(fr5_reader)가 맞물리는지."""
import json

import pytest

from analysis import fr5_run as R
from analysis.fr5_reader import read_fr5_log


@pytest.fixture
def runs(tmp_path, monkeypatch):
    monkeypatch.setenv("GLR_RUNS_DIR", str(tmp_path))
    return tmp_path


def test_nothing_logged_without_run(runs):
    R.log_event("grasp", "pick_item", result="ok")
    R.log_vision("tray_scan", "pick_item", "found")
    assert R.current_run() is None
    assert list(runs.iterdir()) == []


def test_start_log_end_roundtrip(runs):
    run = R.start("kitting", "S2/fr5", "시험", force=False)
    assert R.current_run() == run
    R.log_event("grasp", "pick_item", item="lemon", result="fail", cause_code="TOOL_FAILED")
    R.log_vision("tray_scan", "pick_item", "found", score=7.5, item="lemon")
    R.end("fail", "TOOL_FAILED", "레몬을 못 집음")
    assert R.current_run() is None

    log = read_fr5_log(run)
    assert log.meta["task"] == "kitting" and log.meta["started_epoch"] > 0
    steps = [e["step"] for e in log.events]
    assert steps == ["task_start", "grasp", "task_end"]
    assert log.events[-1]["detail"] == {"status": "fail", "reason": "레몬을 못 집음"}
    assert log.vision[0]["kind"] == "tray_scan" and log.vision[0]["item"] == "lemon"


def test_second_start_refused(runs):
    R.start("kitting", "S2/fr5", None, force=False)
    with pytest.raises(SystemExit):
        R.start("kitting", "S2/fr5", None, force=False)


def test_step_env():
    env = R.step_env("place", "grape", 3)
    assert (env["GLR_STEP"], env["GLR_ITEM"], env["GLR_SLOT"]) == ("place", "grape", "3")
    assert "GLR_ATTEMPT" not in env


def test_numpy_like_values_serialize(runs):
    class Arr:
        def tolist(self):
            return [1.0, 2.0]

    run = R.start("kitting", "S2/fr5", None, force=False)
    R.log_vision("tray_look", "pick_item", "found", detail={"xy": Arr()})
    row = json.loads((run / "fr5_log" / "vision.jsonl").read_text().splitlines()[0])
    assert row["detail"]["xy"] == [1.0, 2.0]
