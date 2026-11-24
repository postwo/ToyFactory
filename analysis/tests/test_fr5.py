"""FR5 로그 → 요약 → 프롬프트 시험. ROS·AI 서버 없이 돈다 (가짜 로그를 임시 폴더에 만들어 쓴다).

    python3 -m pytest analysis/tests
"""
import json

import pytest

from analysis.fake_fr5_log import make_samples
from analysis.fr5_reader import Fr5LogError, has_fr5_log, read_fr5_log
from analysis.prompt import build_fr5_prompt
from analysis.summarize_fr5 import summarize_fr5


@pytest.fixture(scope="module")
def runs(tmp_path_factory):
    root = tmp_path_factory.mktemp("runs")
    make_samples(root)
    return root


def summary(runs, name):
    return summarize_fr5(read_fr5_log(runs / name), name)


def metrics(s):
    return {a["metric"] for a in s["anomalies"]}


def test_normal_run_has_no_anomalies(runs):
    s = summary(runs, "fr5_sample_01")
    assert s["outcome"] == {"status": "done", "items_placed": 10, "items_planned": 10, "stopped_by": None}
    assert s["anomalies"] == []
    assert s["vision"]["card"]["recognized"] is True
    assert all(i["result"] == "placed" for i in s["items"])


def test_grasp_miss_flags_vision(runs):
    s = summary(runs, "fr5_sample_02")
    assert s["outcome"]["status"] == "done"
    assert {"fr5.failures", "fr5.vision.tray_low_confidence", "fr5.vision.tray_position_shift"} <= metrics(s)
    orange = next(i for i in s["items"] if i["item"] == "orange")
    assert orange["attempts"] == 2 and orange["result"] == "placed"
    assert s["failures"][0]["cause_code"] == "GRASP_EMPTY"


def test_card_unknown_aborts(runs):
    s = summary(runs, "fr5_sample_03")
    assert s["outcome"]["status"] == "aborted" and s["outcome"]["stopped_by"] == "CARD_UNKNOWN"
    assert {"fr5.task.not_done", "fr5.vision.card_unrecognized", "fr5.vision.card_small"} <= metrics(s)
    assert s["items"] == []


def test_drop_found_in_gripper_samples(runs):
    s = summary(runs, "fr5_sample_04")
    lost = s["gripper"]["holding_lost"]
    assert len(lost) == 1 and lost[0]["item"] == "pineapple" and lost[0]["step"] == "carry"
    assert {"fr5.gripper.holding_lost", "fr5.grip.shallow", "fr5.carry.fast"} <= metrics(s)


def test_prompt_hides_run_name_and_fits(runs):
    s = summary(runs, "fr5_sample_02")
    prompt = build_fr5_prompt(s)
    assert "fr5_sample_02" not in prompt
    assert "{summary_json}" not in prompt
    assert len(prompt) < 30000  # AI 서버 max_prompt_chars


def test_broken_last_line_is_counted(runs, tmp_path):
    run = tmp_path / "cut"
    (run / "fr5_log").mkdir(parents=True)
    src = runs / "fr5_sample_03" / "fr5_log"
    for f in ("meta.json", "events.jsonl", "vision.jsonl", "samples.jsonl"):
        (run / "fr5_log" / f).write_text((src / f).read_text())
    with open(run / "fr5_log" / "events.jsonl", "a") as fh:
        fh.write('{"t": 9.0, "step": "gra')  # 기록 중 끊김
    s = summarize_fr5(read_fr5_log(run), "cut")
    assert s["log"]["bad_lines"] == 1 and "fr5.log.bad_lines" in metrics(s)


def test_missing_or_unknown_log(tmp_path):
    assert not has_fr5_log(tmp_path)
    with pytest.raises(Fr5LogError):
        read_fr5_log(tmp_path)
    (tmp_path / "fr5_log").mkdir()
    (tmp_path / "fr5_log" / "meta.json").write_text(json.dumps({"schema": "other/9"}))
    with pytest.raises(Fr5LogError):
        read_fr5_log(tmp_path)
