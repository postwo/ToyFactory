"""꼬챙이 순환과 추가 보상 수식 (MuJoCo 없이 실행).  python3 -m pytest tests"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from env_rules import load_rules          # noqa: E402
from kit_cycle import KitCycle            # noqa: E402
from rewards import EventReward, ShapingReward  # noqa: E402

PIECES = [f"p{i}" for i in range(10)]
CELLS = [0.034, 0.04, 0.04, 0.041, 0.04]
WIDTHS = {n: 0.033 for n in PIECES} | {"p0": 0.036}      # p0 은 좁은 첫 칸에 못 들어간다


def make():
    return KitCycle(PIECES, WIDTHS, CELLS, n_skewers=2), np.random.default_rng(0)


def test_fills_first_then_second_then_resets():
    cycle, rng = make()
    cycle.start(rng)
    seen = []
    events = []
    for _ in range(10):
        seen.append((cycle.skewer, cycle.target, len(cycle.stack), len(cycle.other)))
        events.append(cycle.advance(rng))
    assert [s[0] for s in seen] == [0] * 5 + [1] * 5
    assert [s[2] for s in seen] == [0, 1, 2, 3, 4] * 2
    assert [s[3] for s in seen] == [0] * 5 + [5] * 5               # 2번을 꽂는 동안 1번은 5개 그대로
    assert len({s[1] for s in seen}) == 10                         # 한 바퀴에서 과일이 겹치지 않는다
    assert events == ["piece"] * 4 + ["box"] + ["piece"] * 4 + ["cycle"]
    assert (cycle.skewer, cycle.used, cycle.other) == (0, 0, [])   # 다시 처음


def test_many_cycles_respect_cell_width():
    cycle, rng = make()
    cycle.start(rng)
    for _ in range(300):
        assert len(set(cycle.cells)) == 5 and all(WIDTHS[n] <= w + 0.0005 for n, w in zip(cycle.cells, CELLS))
        assert not set(cycle.cells) & set(cycle.other)
        cycle.advance(rng)


def test_start_on_second_skewer_fills_first():
    cycle, rng = make()
    cycle.start(rng, skewer=1, used=2)
    assert len(cycle.other) == 5 and len(cycle.stack) == 2
    assert not set(cycle.other) & set(cycle.cells)


def test_shaping_rewards():
    s = ShapingReward(load_rules()["reward"])
    assert s.upright(1.0, 0.9) > s.upright(0.5, 0.9) > s.upright(0.0, 0.9) == 0.0
    assert s.upright(1.0, 0.1) == 0.0                              # 덜 들어 올렸으면 없음
    assert s.upright(-1.0, 0.9) == s.upright(1.0, 0.9)
    assert s.centering(0.0) == s.center_weight > s.centering(0.003) > s.centering(0.01) > 0
    assert s.force_penalty(None) == s.force_penalty(s.force_free) == 0.0
    assert s.force_penalty(s.force_free + 2) == 2 * s.force_per_newton
    assert s.force_penalty(1000.0) == s.force_penalty_cap


def step(ev, **over):
    state = dict(closing=False, grasped=False, lift=0.0, offset=0.0, bottom_below_tip=-0.1, hole_dist=0.2,
                 hole_upright=True, ended_without_success=False)
    return ev.update(**(state | over))


def test_events_good_grasp_and_insert_once():
    ev = EventReward(load_rules()["events"])
    reward, events = step(ev, closing=True, grasped=True, lift=0.06)
    assert events == ["good_lift"] and reward == ev.cfg["good_lift"]
    assert step(ev, closing=True, grasped=True, lift=0.1) == (0.0, [])           # 한 번만
    inside = dict(closing=True, grasped=True, lift=0.1, bottom_below_tip=0.01, hole_dist=0.001)
    assert step(ev, **inside)[1] == ["insert"]
    assert step(ev, **inside) == (0.0, [])
    assert step(ev, bottom_below_tip=0.02, hole_dist=0.001, lift=0.1) == (0.0, [])  # 막대에 놓는 것은 낙하가 아니다


def test_events_penalties():
    ev = EventReward(load_rules()["events"])
    seen = []
    for _ in range(6):                                       # 헛집기를 여섯 번 해도 miss_max 번만 감점
        for _ in range(int(ev.cfg["miss_wait"]) + 1):
            seen += step(ev, closing=True)[1]
        step(ev)
    assert seen == ["miss_grasp"] * int(ev.cfg["miss_max"])
    ev.reset()
    assert step(ev, closing=True, grasped=True, lift=0.06, offset=0.02)[1] == ["bad_lift"]
    near = dict(closing=True, grasped=True, lift=0.1, bottom_below_tip=0.0, hole_dist=0.015)
    assert step(ev, **near)[1] == ["miss_rod"]
    assert step(ev, **near)[1] == []
    assert step(ev, closing=True, lift=0.1)[1] == ["drop"]
    reward, events = step(ev, ended_without_success=True)
    assert events == ["fail"] and reward < 0
