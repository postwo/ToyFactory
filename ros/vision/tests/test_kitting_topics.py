"""키팅 진행 토픽 (Unity 로 가는 /kitting/*) 시험. ROS·로봇 없이 발행 함수를 가짜로 끼운다."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "kitting"))

import kitting_topics as KT  # noqa: E402


def make(**kw):
    sent = []
    return KT.KittingTopics(publish=lambda topic, data: sent.append((topic, json.loads(data))), clock=lambda: 100.0, **kw), sent


def test_picked_names_item_and_target_slot():
    t, sent = make()
    t.picked("grape", 1, "꼬치 1")
    assert sent == [("/kitting/picked_item", {"event": "picked", "stamp": 100.0, "item": "grape", "target_slot": 1, "title": "꼬치 1"})]


def test_placed_reports_item_slot_and_count():
    t, sent = make()
    assert t.placed("grape", 1, "꼬치 1") is False
    t.placed("lemon", 2, "꼬치 1")
    assert [(s[0], s[1]["item"], s[1]["slot"], s[1]["placed_count"]) for s in sent] == [
        ("/kitting/placed_item", "grape", 1, 1), ("/kitting/placed_item", "lemon", 2, 2)]
    assert all(s[1]["slot_count"] == 5 for s in sent)


def test_complete_is_sent_once_after_slot_5_with_all_slots():
    t, sent = make()
    items = ["blueberry", "strawberry", "orange", "grape", "starfruit"]
    done = [t.placed(it, n, "꼬치 1") for n, it in enumerate(items, 1)]
    assert done == [False] * 4 + [True]
    topics = [s[0] for s in sent]
    assert topics.count("/kitting/kitbox_complete") == 1 and topics[-1] == "/kitting/kitbox_complete"
    comp = sent[-1][1]
    assert comp["complete"] is True and comp["slots"] == {str(n): it for n, it in enumerate(items, 1)}
    assert comp["prefilled_slots"] == [] and sent[-2][1]["placed_count"] == 5


def test_resumed_run_counts_prefilled_slots_and_completes_at_slot_5():
    t, sent = make(prefilled=[1, 2])
    t.placed("orange", 3)
    t.placed("grape", 4)
    t.placed("kiwi", 5)
    assert sent[0][1]["placed_count"] == 3                      # 앞 2칸은 이미 참
    comp = sent[-1][1]
    assert comp["prefilled_slots"] == [1, 2] and sorted(comp["slots"]) == ["3", "4", "5"]


def test_new_empty_box_restarts_the_count_for_the_second_cycle():
    t, sent = make()
    for n in range(1, 6):
        t.placed(f"a{n}", n)
    sent.clear()
    t.placed("b1", 1)                                           # 나중 꼬치: 빈 박스에서 1번 칸부터
    assert sent[0][1]["placed_count"] == 1
    for n in range(2, 6):
        t.placed(f"b{n}", n)
    comp = [s for s in sent if s[0] == "/kitting/kitbox_complete"][0][1]
    assert comp["slots"] == {str(n): f"b{n}" for n in range(1, 6)}


def test_disabled_sends_nothing_and_never_raises():
    t, sent = make()
    t.enabled = False
    t.picked("grape", 1)
    t.placed("grape", 1)
    assert sent == []


def test_ros_failure_does_not_stop_kitting(monkeypatch, capsys):
    t = KT.KittingTopics(clock=lambda: 1.0)
    monkeypatch.setattr(KT.KittingTopics, "_ensure_ros", lambda self: (setattr(self, "_failed", True), False)[1])
    t.picked("grape", 1)                                        # _ensure_ros 가 False → 예외 없이 지나간다
    t.placed("grape", 1)


def test_real_ros_publishing_does_not_block_default_rclpy_init(monkeypatch):
    """run_kitting 은 칸 찾기에서 같은 프로세스의 기본 컨텍스트로 rclpy.init()/shutdown() 을 여러 번 부른다.
    토픽 발행기가 기본 컨텍스트를 붙들면 'Context.init() must only be called once' 로 죽는다 (2026-11-30 실제로 남)."""
    rclpy = __import__("pytest").importorskip("rclpy")
    monkeypatch.setenv("ROS_DOMAIN_ID", "98")                  # 다른 도메인: 진짜 토픽과 섞이지 않게
    t = KT.KittingTopics(clock=lambda: 1.0)
    t.picked("grape", 1)
    t.placed("grape", 1)
    assert t._node is not None and not t._failed
    for _ in range(2):                                          # find_items.grab() 처럼 init → shutdown 을 반복
        rclpy.init()
        rclpy.shutdown()
    t.close()
