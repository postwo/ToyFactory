"""삽입 자동 기록 (실물 없음): 값은 그대로 지나가고, 기록이 실패해도 작업은 계속한다."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

SIDE = Path(__file__).resolve().parents[1] / "side_view"
sys.path.insert(0, str(SIDE))

import record as REC  # noqa: E402

SHOW = "관절 [deg]  :     -0.970  -123.859   -50.276   -79.198    95.168    20.365\nTCP 위치 [mm]: x 803.837, y -92.352, z 324.922\nTCP 자세 [deg]: rx -165.946, ry 10.411, rz -109.290\n"


def fake_run(fail_move=False):
    def move(x, y, z, rpy, vel):
        if fail_move:
            raise RuntimeError("닿지 않음")
    robot = SimpleNamespace(_tool=lambda *a, **k: SHOW, move=move, gripper=lambda: (2, 47), grip=lambda p, force=30: None)
    webcam = SimpleNamespace(frame=lambda: np.zeros((4, 4, 3), np.uint8), hole_offset=lambda **k: (1.0, 2.0, 3.0),
                             rod_push=lambda a, b, c: (1, 0, 0.9))
    return SimpleNamespace(robot=robot, webcam=webcam, insert={"measure_z": 200}, _match_photo=lambda z, x, y, r, s, f: (x + 1.5, y - 0.5, True))


def events(folder):
    return [json.loads(line) for line in (folder / "events.jsonl").read_text().splitlines()]


def test_records_one_insertion_and_passes_values_through(tmp_path):
    rec, run = REC.Recorder(tmp_path), fake_run()
    rec.attach(run)
    with rec.fruit("lemon", 2, {"xy": [100.0, 200.0], "grip_percent": 45}):
        assert run.robot._tool("pose_tool", "show") == SHOW
        assert run.robot.gripper() == (2, 47)
        run.webcam.frame()
        run.robot.move(100, 200, 200, [180, 0, 0], 60)
        assert run._match_photo(200, 100.0, 200.0, {}, None, None) == (101.5, 199.5, True)
        run.robot.grip(100)
    (row,) = REC.attempts(tmp_path)
    assert row["result"] == "released" and row["released"] and row["grip_percent"] == 47 and row["rod"] == 2
    assert row["shift_from_ref_mm"] == [1.5, -0.5] and row["moves"] == 1
    seen = events(Path(row["folder"]))
    pose = next(e for e in seen if e["kind"] == "pose")
    assert pose["tcp"] == [803.837, -92.352, 324.922] and len(pose["joints"]) == 6
    assert list(Path(row["folder"]).glob("*_match_200.jpg")) and list(Path(row["folder"]).glob("*_before_release.jpg"))


def test_stop_is_recorded_and_reraised(tmp_path):
    rec, run = REC.Recorder(tmp_path), fake_run(fail_move=True)
    rec.attach(run)
    with pytest.raises(RuntimeError, match="닿지 않음"):
        with rec.fruit("grape", 1, None):
            run.robot.move(0, 0, 0, [0, 0, 0], 60)
    (row,) = REC.attempts(tmp_path)
    assert row["result"] == "stopped" and "닿지 않음" in row["reason"] and not row["released"]


def test_unwritable_folder_does_not_stop_the_work(tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    rec, run = REC.Recorder(blocker), fake_run()
    rec.attach(run)
    with rec.fruit("grape", 1, None):
        run.robot.move(0, 0, 0, [0, 0, 0], 60)
        assert run.robot.gripper() == (2, 47)


def test_label_and_csv(tmp_path):
    rec = REC.Recorder(tmp_path)
    with rec.fruit("kiwi", 1, None):
        pass
    REC.main(["label", "last", "fail", "옆을", "눌렀음"], tmp_path)
    REC.main(["csv"], tmp_path)
    assert REC.attempts(tmp_path)[0]["human_ok"] is False
    assert "옆을 눌렀음" in (tmp_path / "insertions.csv").read_text(encoding="utf-8-sig")
