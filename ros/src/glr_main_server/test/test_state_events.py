"""/state_event 발행 시험 (ROS 없이, 가짜 스킬·가짜 LIMO)."""
import math
import threading
import time

from glr_main_server import state_events
from glr_main_server.order_log import OrderLog
from glr_main_server.skills import MockSkillRunner, SkillResult
from glr_main_server.state import StatusStore
from glr_main_server.state_machine import DONE, PAUSED, OrderManager, StepPolicy, build_plan


def wait_for(cond, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.01)
    return False


def make(tmp_path, runner=None, on_event=None):
    store = StatusStore(mock=True, health_timeout_s=30.0, domains={'limo': 10, 'control': 11},
                        ai_server_url='x', instance_id='me')

    def limo_cmd(action):
        def move():
            store.on_limo_state('REVERSING')
            time.sleep(0.05)
            store.on_limo_state('IDLE')
        threading.Thread(target=move, daemon=True).start()

    events = []
    manager = OrderManager(store, runner or MockSkillRunner(0.01, {}), limo_cmd, OrderLog(tmp_path),
                           {'default': StepPolicy(timeout_s=2, retries=0, on_fail='pause')},
                           ['kiwi', 'lemon'], tick_s=0.01, watch_s=0.02,
                           on_event=on_event or events.append)
    for name in ('camera_server', 'control'):
        store.on_health(name, 0, 30.0, 5.0, True, '')
    store.on_limo_state('IDLE')
    return manager, store, events


def arrive(store):
    store.on_station(4, 0.004, 0.07, math.pi + 0.02)
    store.on_limo_state('DOCKED')


def codes(events):
    return [e['code'] for e in events]


def test_values_without_measurement_are_omitted():
    assert state_events.event('MATCH_FAIL', fruit=None, item_no=1) == {'code': 'MATCH_FAIL', 'item_no': 1}


def test_arrival_is_left_to_the_limo():
    plan = build_plan(['kiwi'], False)

    assert state_events.step_succeeded(plan, plan[0]) == []


def test_delivery_to_skewers_in_order(tmp_path):
    manager, store, events = make(tmp_path)
    try:
        order = manager.create(['kiwi', 'lemon'])
        manager.start(order.id)
        arrive(store)

        assert wait_for(lambda: order.state == DONE)
        assert codes(events) == ['LID_OPEN', 'SKEWERING', 'ITEM_SKEWERED', 'ITEM_SKEWERED', 'ALL_SKEWERED']
        assert [e['fruit'] for e in events if e['code'] == 'ITEM_SKEWERED'] == ['kiwi', 'lemon']
    finally:
        manager.shutdown()


class FailingScan(MockSkillRunner):
    def run(self, skill, target, cancel, timeout_s):
        if skill == 'scan':
            return SkillResult(False, reason='not found')
        return super().run(skill, target, cancel, timeout_s)


def test_missing_fruit_is_reported_and_resume_follows(tmp_path):
    manager, store, events = make(tmp_path, runner=FailingScan(0.01, {}))
    try:
        order = manager.create(['kiwi'])
        manager.start(order.id)
        arrive(store)

        assert wait_for(lambda: order.state == PAUSED)
        assert events[-1] == {'code': 'MATCH_FAIL', 'fruit': 'kiwi', 'item_no': 1}

        manager.resume(order.id)
        assert 'OPERATOR_RESUME' in codes(events)
    finally:
        manager.shutdown()


def test_user_pause_and_emergency_stop(tmp_path):
    manager, store, events = make(tmp_path)
    try:
        order = manager.create(['kiwi'])
        manager.start(order.id)
        manager.pause(order.id)
        assert codes(events) == ['OPERATOR_PAUSE']

        manager.resume(order.id)
        store.set_estop(True)
        # 상태가 바뀐 직후에 사건이 나가므로 사건을 기다린다.
        assert wait_for(lambda: codes(events)[-1] == 'ESTOP_BUTTON')
        assert order.state == PAUSED
    finally:
        manager.shutdown()


def test_publish_failure_does_not_stop_the_order(tmp_path):
    def broken(_):
        raise RuntimeError('publish failed')

    manager, store, _ = make(tmp_path, on_event=broken)
    try:
        order = manager.create(['kiwi'])
        manager.start(order.id)
        arrive(store)

        assert wait_for(lambda: order.state == DONE)
    finally:
        manager.shutdown()
