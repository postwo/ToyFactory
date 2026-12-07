"""kitting_skewer: 순서와 멈춤 판단을 가짜 서버·로봇으로 본다 (실물 없음)."""
import json
import sys
import time
from pathlib import Path

import pytest
from dataclasses import replace

KIT = Path(__file__).resolve().parents[1] / "kitting"
sys.path.insert(0, str(KIT))
sys.path.insert(0, str(KIT.parent))

import process_launcher as L  # noqa: E402
import kitting_skewer as K  # noqa: E402


CONFIG = K.SkewerConfig.load()


def test_read_fruits_rejects_old_card(tmp_path):
    f = tmp_path / "card_state.json"
    f.write_text(json.dumps({"read_at": "2026-12-01 16:18:01", "fruits": ["blueberry", "lemon"]}))
    cards = K.CardFruits(f)
    with pytest.raises(K.Stop) as e:
        cards.read(time.time())
    assert e.value.code == "CARD_STALE"
    assert cards.read(time.time(), "grape, lemon") == ["grape", "lemon"]
    assert cards.read(0.0) == ["blueberry", "lemon"]


def test_launcher_with_skewer_runs_pipeline():
    spawned = []
    launcher = L.ProcessLauncher(lambda args: spawned.append(args), [], confirm=True, say=lambda m: None, with_skewer=True)
    launcher.command("START")
    assert spawned[0][1].endswith("kitting_skewer.py") and "--plan-only" not in spawned[0]


class FakeLink:
    def __init__(self, replies):
        self.sent, self.replies, self.closed = [], replies, False

    def send_arm_clear(self, phase, round_no=1):
        self.sent.append(phase if round_no == 1 else f"{phase}:{round_no}")

    def wait(self, topic, timeout_s):
        return self.replies.get(topic)

    def close(self):
        self.closed = True


class FakeArm:
    def __init__(self, steps):
        self.steps = steps

    def goto(self, pose):
        self.steps.append(pose)


class FakeTools:
    def __init__(self, steps, fail=False):
        self.steps, self.fail = steps, fail

    def run(self, args, what, code):
        self.steps.append(what)
        if self.fail:
            raise K.Stop("x", code)


class FakeNotify:
    def __init__(self, steps):
        self.steps = steps

    def emit(self, code, **kw):
        self.steps.append(code)

    def set_round(self, number):
        self.steps.append(f"라운드{number}")


def pipeline(link, fail=False, rounds=1):
    steps = []
    cards = type("C", (), {"read": lambda self, t, o=None, key="fruits": ["grape", "lemon"] if key == "fruits" else ["kiwi"]})()
    p = K.KittingSkewerPipeline(replace(CONFIG, rounds=rounds), FakeArm(steps), FakeTools(steps, fail), link, cards, FakeNotify(steps), say=lambda m: None)
    return p, steps


def test_two_rounds_use_second_rod_and_finish_once():
    link = FakeLink({CONFIG.topic_start: {}, CONFIG.topic_limo_home: {}})
    p, steps = pipeline(link, rounds=2)
    p.run()
    one = [*CONFIG.leave_kitbox, "꼬치 꽂기 (2개)", *CONFIG.retreat, *CONFIG.back_to_kitbox]
    two = [*CONFIG.leave_kitbox, "꼬치 꽂기 (1개)", *CONFIG.retreat, *CONFIG.back_to_kitbox]
    assert steps == ["키팅", *one, "라운드2", "키팅 (라운드 2)", *two, "DONE"]
    assert link.sent == ["kitting", "skewer", "kitting:2", "skewer:2"]


def test_resume_continues_kitting_of_that_round_then_goes_on():
    link = FakeLink({CONFIG.topic_start: {}, CONFIG.topic_limo_home: {}})
    p, steps = pipeline(link, rounds=2)
    p.run(resume_round=2)
    two = [*CONFIG.leave_kitbox, "꼬치 꽂기 (1개)", *CONFIG.retreat, *CONFIG.back_to_kitbox]
    assert steps == ["라운드2", "키팅 이어 하기", *two, "DONE"]


def test_full_order_over_topics():
    link = FakeLink({CONFIG.topic_start: {}, CONFIG.topic_limo_home: {}})
    p, steps = pipeline(link)
    p.run(skip_kitting=True)
    assert steps == [*CONFIG.leave_kitbox, "꼬치 꽂기 (2개)", *CONFIG.retreat, *CONFIG.back_to_kitbox, "DONE"]
    assert link.sent == ["kitting", "skewer"]


def test_kitting_runs_first_unless_skipped():
    p, steps = pipeline(FakeLink({CONFIG.topic_start: {}, CONFIG.topic_limo_home: {}}))
    p.run()
    assert steps[0] == "키팅"


def test_no_arrival_stops_without_skewering():
    link = FakeLink({})
    p, steps = pipeline(link)
    with pytest.raises(K.Stop) as e:
        p.run(skip_kitting=True)
    assert e.value.code == "LIMO_NOT_ARRIVED" and link.sent == ["kitting", "abort"]
    assert "꼬치 꽂기 (2개)" not in steps


def test_skewer_failure_tells_server_abort():
    link = FakeLink({CONFIG.topic_start: {}})
    p, _ = pipeline(link, fail=True)
    with pytest.raises(K.Stop):
        p.run(skip_kitting=True)
    assert link.sent == ["kitting", "abort"]


def test_config_values_come_from_yaml():
    assert CONFIG.leave_kitbox[-1] == "via_wall_assemble" and CONFIG.topic_arm_clear == "/skewer/arm_clear"


def test_assembly_side_gap_separates_the_two_sides_of_the_wall():
    # 2026-12-03 가르친 값. 조립 구간 근처는 작고, 벽 너머 키팅 쪽은 크다
    near, scan = [-129, -82, -101, -88, 86, 34], [-123, -140, -23, -100, 81, 55]
    assert K.assembly_side_gap([-144, -81, -99, -88, 86, 34], near, scan) < 20
    assert K.assembly_side_gap([-41, -76, -99, -88, 86, 34], near, scan) > 70     # via_wall_kitbox
    assert K.assembly_side_gap([-47, -126, -39, -74, 85, 39], near, scan) > 70    # scan_kitbox_r
