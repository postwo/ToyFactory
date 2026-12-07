"""실제 FR5 기록 형식(사람이 단계마다 도구를 돌림)의 요약 규칙 시험. 로봇 없이 작은 로그를 만들어 쓴다.

    PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest analysis/tests
"""
import datetime as dt
import json

import pytest

from analysis.fr5_reader import read_fr5_log
from analysis.summarize_fr5 import summarize_fr5

T0 = dt.datetime(2026, 11, 28, 21, 0, 0).timestamp()


def _write(run, meta, events, samples=(), vision=()):
    d = run / "fr5_log"
    d.mkdir(parents=True)
    (d / "meta.json").write_text(json.dumps(meta))
    for name, rows in (("events", events), ("samples", samples), ("vision", vision)):
        (d / f"{name}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))


def _ev(t, step, item=None, **kw):
    e = {"t": t, "tool": kw.pop("tool", "tray_pick_tool"), "step": step, "result": kw.pop("result", "ok")}
    if item:
        e["item"] = item
    e.update(kw)
    return e


def _grape_flow(t=100.0):
    """포도 한 개: 열기(위치 오판) → hover → 내려가 잡기 → 운반 → 놓기 2번 기록 → 열기 → 올라가기."""
    return [
        _ev(t, "approach", "grape", action="open", result="fail", cause_code="GRIPPER_POS_MISMATCH",
            detail={"target_pos": 100, "final_pos": 0, "state": 1}),
        _ev(t + 5, "approach", "grape", action="MoveL", target_tcp=[733, 132, 250, 180, 0, -109], detail={}),
        _ev(t + 10, "pick", "grape", tool="pick_item", detail={"stage": "hover", "xy": [733.2, 132.2], "yaw": -109.3}),
        _ev(t + 20, "approach", "grape", tool="nudge_tool", action="MoveL", target_tcp=[726.2, 132.2, 18, 180, 0, -99.3]),
        _ev(t + 25, "grasp", "grape", action="MoveL", target_tcp=[726.2, 132.2, -58, 180, 0, -99.3], duration_s=5),
        _ev(t + 27, "grasp", "grape", action="close", detail={"target_pos": 0, "final_pos": 76, "state": 2}),
        _ev(t + 30, "grasp", "grape", action="MoveL", target_tcp=[726.2, 132.2, 18, 180, 0, -99.3]),
        _ev(t + 50, "carry", "grape", tool="pose_tool", action="MoveJ", vel=10, duration_s=20),
        _ev(t + 70, "place", "grape", slot=1, tool="nudge_tool", action="MoveL", target_tcp=[535, -713, 150, 180, 0, -176]),
        _ev(t + 80, "place", "grape", slot=1, tool="nudge_tool", action="MoveL", target_tcp=[535, -713, 80.5, 180, 0, -176]),
        _ev(t + 82, "release", "grape", slot=1, tool="gripper_tool", action="open", detail={"final_pos": 97}),
        _ev(t + 90, "release", "grape", slot=1, tool="nudge_tool", action="MoveL",
            target_tcp=[535, -713, 150, 180, 0, -176], detail={"start_tcp": [535, -713, 80.5, 180, 0, -176]}),
    ]


@pytest.fixture
def real_run(tmp_path):
    run = tmp_path / "20261128_210000_host_kitting"
    events = [
        {"t": 0.0, "tool": "fr5_run", "step": "task_start", "task": "kitting"},
        _ev(20, "move", tool="pose_tool", action="MoveJ", result="fail", cause_code="SDK_ERROR",
            detail={"sdk_code": 186, "pose": "scan_kitbox_r"}),
        {"t": 30.0, "tool": "fr5_run", "step": "note", "result": "fail", "cause_code": "EXTERNAL_CONTROL",
         "detail": {"text": "다른 PC 가 쓰는 듯", "by": "human"}},
        {"t": 60.0, "tool": "fr5_run", "step": "note", "cause_code": "PATH_COLLISION",
         "detail": {"text": "정정: 앞 메모의 EXTERNAL_CONTROL 은 틀림. 벽 충돌이라 사람이 멈춤", "by": "human"}},
        *_grape_flow(),
        {"t": 300.0, "tool": "fr5_run", "step": "task_end", "result": "ok",
         "detail": {"status": "done", "reason": "포도 1개. hover 손 보정"}},
    ]
    # 예전 판(log_version 없음) 실제 기록: 열림 100 % 가 상태 2 로 찍혀 있다
    samples = [{"t": 1.0 + i, "tcp": [0, 0, 0, 0, 0, 0], "gripper_pos": 100, "gripper_state": 2} for i in range(5)]
    samples += [{"t": 128.0, "tcp": [0, 0, 0, 0, 0, 0], "gripper_pos": 76, "gripper_state": 1},
                {"t": 160.0, "tcp": [0, 0, 0, 0, 0, 0], "gripper_pos": 76, "gripper_state": 1}]
    taken = dt.datetime.fromtimestamp(T0 + 175).strftime("%Y%m%d_%H%M%S")
    vision = [
        {"t": 178.0, "tool": "place_item", "kind": "kitbox", "result": "found",
         "detail": {"photo": f"/repo/ros/vision/results/kitting/place_{taken}/scan.npz"}},
        {"t": 179.0, "tool": "place_item", "kind": "kitbox", "result": "full", "cause_code": "KITBOX_FULL",
         "detail": {"photo": "results/kitting/kitbox_20261127/scan_kitbox_r_after5_210306.npz"}},
        {"t": 180.0, "tool": "place_item", "kind": "kitbox", "result": "found",
         "detail": {"photo": f"results/kitting/place_{taken}/scan.npz"}},  # 한참 뒤 같은 사진을 다시 돌림
    ]
    vision[2]["t"] = 900.0
    meta = {"schema": "fr5_log/1", "task": "kitting", "scenario": "S2/fr5", "source": "real", "started_epoch": T0}
    _write(run, meta, events, samples, vision)
    return run


def test_real_run_counts_each_item_once(real_run):
    s = summarize_fr5(read_fr5_log(real_run), real_run.name)
    assert s["outcome"]["items_placed"] == 1
    assert s["outcome"]["reason"].startswith("포도")
    (grape,) = s["items"]
    assert grape["slot"] == 1 and grape["result"] == "placed"
    assert grape["vision_to_grasp_mm"] == [-7.0, 0.0] and grape["vision_to_grasp_yaw_deg"] == 10.0
    assert grape["release_z_mm"] == 80.5 and grape["place_z_mm"] == [80.5]
    assert grape["manual_nudges"] == {"approach": 1, "place": 2, "release": 1}
    assert grape["gripper_pos_closed"] == 76


def test_mismatch_that_continued_is_a_warning(real_run):
    s = summarize_fr5(read_fr5_log(real_run), real_run.name)
    assert [w["cause_code"] for w in s["warnings"]] == ["GRIPPER_POS_MISMATCH"]
    assert "GRIPPER_POS_MISMATCH" not in {f["cause_code"] for f in s["failures"]}
    assert "fail_codes" not in s["items"][0]


def test_corrected_note_is_not_a_failure(real_run):
    s = summarize_fr5(read_fr5_log(real_run), real_run.name)
    codes = [f["cause_code"] for f in s["failures"]]
    assert codes == ["SDK_ERROR"]
    old, new = s["human_notes"][:2]
    assert old["superseded"] is True and "superseded" not in new
    assert s["log"]["ignored"]["superseded_notes"] == 1


def test_offline_kitbox_rows_are_dropped(real_run):
    s = summarize_fr5(read_fr5_log(real_run), real_run.name)
    assert s["vision"]["kitbox"]["count"] == 1
    assert "vision_cause_codes" not in s["vision"]
    assert s["log"]["ignored"]["offline_kitbox_rows"] == 2


def test_old_real_gripper_state_is_not_used(real_run):
    s = summarize_fr5(read_fr5_log(real_run), real_run.name)
    assert s["gripper"]["holding_lost"] == []
    assert "position" in s["gripper"]["method"]
    m = {a["metric"] for a in s["anomalies"]}
    assert {"fr5.failures", "fr5.human_intervention", "fr5.vision.hover_corrected_by_hand"} <= m
    assert "fr5.gripper.holding_lost" not in m


def test_drop_found_by_position(tmp_path):
    run = tmp_path / "drop"
    events = _grape_flow()
    samples = [{"t": 140.0, "tcp": [0, 0, 0, 0, 0, 0], "gripper_pos": 76, "gripper_state": 1},
               {"t": 145.0, "tcp": [0, 0, 0, 0, 0, 0], "gripper_pos": 0, "gripper_state": 0}]
    _write(run, {"schema": "fr5_log/1", "source": "real", "started_epoch": T0}, events, samples)
    lost = summarize_fr5(read_fr5_log(run), "drop")["gripper"]["holding_lost"]
    assert len(lost) == 1 and lost[0]["item"] == "grape" and lost[0]["gripper_pos_after"] == 0


def test_note_corrects_flag(tmp_path, monkeypatch):
    from analysis import fr5_run
    monkeypatch.setenv("GLR_RUNS_DIR", str(tmp_path))
    run = fr5_run.start("kitting", "S2/fr5", None, False)
    assert json.loads((run / "fr5_log" / "meta.json").read_text())["log_version"] == fr5_run.LOG_VERSION
    fr5_run.main(["note", "다른 PC", "--fail", "--cause", "EXTERNAL_CONTROL"])
    fr5_run.main(["note", "벽 충돌", "--cause", "PATH_COLLISION", "--corrects", "EXTERNAL_CONTROL"])
    fr5_run.end("done", None, None)
    s = summarize_fr5(read_fr5_log(run), run.name)
    assert s["human_notes"][0]["superseded"] is True
    assert s["failures"] == []


def test_gripper_opened_between_tools_is_not_a_drop(tmp_path):
    run = tmp_path / "outside"
    events = _grape_flow()
    samples = [{"t": 160.0, "tcp": [0, 0, 0, 0, 0, 0], "gripper_pos": 0, "gripper_state": 0}]  # carry 뒤, place 전
    _write(run, {"schema": "fr5_log/1", "source": "real", "started_epoch": T0}, events, samples)
    g = summarize_fr5(read_fr5_log(run), "outside")["gripper"]
    assert g["holding_lost"] == [] and "opened_outside_tools" not in g
