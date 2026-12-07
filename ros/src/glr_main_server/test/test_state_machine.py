"""주문 상태 머신 시험 (ROS 없이, 가짜 스킬·가짜 LIMO)."""
import math
import threading
import time

import pytest
from fastapi.testclient import TestClient

from glr_main_server.api import create_app
from glr_main_server.order_log import OrderLog
from glr_main_server.skills import MockSkillRunner, UnavailableSkillRunner
from glr_main_server.state import StatusStore
from glr_main_server.state_machine import (ABORTED, DONE, FAILED, PAUSED, RUNNING, OrderError,
                                           OrderManager, StepPolicy)

FRUITS = ['orange', 'lime', 'white', 'blue', 'red']


def wait_for(cond, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.01)
    return False


class Rig:
    """상태 저장소 + 가짜 LIMO + 상태 머신을 묶은 시험 도구."""

    def __init__(self, tmp_path, duration=0.02, policies=None, close_lid=False, **mgr_kwargs):
        self.store = StatusStore(mock=True, health_timeout_s=5.0, domains={'limo': 10, 'control': 11},
                                 ai_server_url='x', instance_id='me')
        self.runner = MockSkillRunner(duration, {'pick': 2.5})
        self.limo_cmds: list[str] = []
        self.fr5_clear_at_return: list[bool] = []
        pol = {'default': StepPolicy(timeout_s=2, retries=1, on_fail='pause')}
        pol.update(policies or {})
        self.mgr = OrderManager(self.store, self.runner, self._limo_cmd, OrderLog(tmp_path), pol, FRUITS,
                                close_lid=close_lid, tick_s=0.01, watch_s=0.02, **mgr_kwargs)
        self.heartbeat()
        self.store.on_limo_state('IDLE')

    def heartbeat(self, camera=True, control=True):
        for name, ok in (('camera_server', camera), ('control', control)):
            if ok:
                self.store.on_health(name, 0, 30.0, 5.0, True, '')

    def _limo_cmd(self, action):
        self.limo_cmds.append(action)
        if action == 'return':
            self.fr5_clear_at_return.append(self.store.fr5_clear)   # 인터록: 이미 풀려 있어야 한다
            def move():
                self.store.on_limo_state('REVERSING'); time.sleep(0.05); self.store.on_limo_state('IDLE')
            threading.Thread(target=move, daemon=True).start()

    def arrive(self):
        self.store.on_station(4, 0.004, 0.07, math.pi + 0.02)
        self.store.on_limo_state('DOCKED')

    def state(self, order):
        return order.state

    def close(self):
        self.mgr.shutdown()


@pytest.fixture
def rig(tmp_path):
    r = Rig(tmp_path)
    yield r
    r.close()


def test_full_flow_success(rig):
    o = rig.mgr.create(['orange', 'blue'], 'card')
    assert len(o.plan) == 3 + 2 * 4 + 1          # 박스·뚜껑 + 과일 2개 × 4단계 + release
    rig.mgr.start(o.id)
    assert wait_for(lambda: rig.runner.calls == [] and o.state == RUNNING)
    time.sleep(0.1)
    assert rig.runner.calls == []                 # 도착 전에는 FR5 가 아무것도 하지 않는다
    rig.arrive()
    assert wait_for(lambda: o.state == DONE)
    skills = [c[0] for c in rig.runner.calls]
    assert skills[:2] == ['detect_box', 'open_lid']
    assert skills[2:6] == ['scan', 'pick', 'reinspect', 'insert_skewer']
    assert skills[-1] == 'move_named'             # release 에서 start 로 빠짐
    assert rig.limo_cmds == ['return'] and rig.fr5_clear_at_return == [True]
    assert rig.store.fr5_clear is True
    log = rig.mgr.logs.read(o.id)
    steps = [r for r in log if r['event'] == 'step']
    assert len(steps) == len(o.plan) and all(r['ok'] for r in steps)
    pick = next(r for r in steps if r['skill'] == 'pick')
    assert pick['error_mm'] == 2.5 and pick['retries'] == 0 and pick['camera_fps'] == 30.0
    arrival = next(r for r in steps if r['step'] == 'wait_arrival')
    assert arrival['error_mm'] == pytest.approx(4.0)
    assert log[-1]['event'] == 'order_finished' and log[-1]['state'] == DONE


def test_fr5_not_clear_while_working(rig):
    o = rig.mgr.create(['orange'])
    rig.store.set_fr5_clear(True)
    rig.mgr.start(o.id)
    rig.arrive()
    assert wait_for(lambda: rig.runner.calls)
    assert rig.store.fr5_clear is False           # FR5 가 작업 영역에 있는 동안 LIMO 는 출발하면 안 된다
    assert wait_for(lambda: o.state == DONE)


def test_retry_then_success(rig):
    rig.runner.inject_failure('pick', 1)
    o = rig.mgr.create(['blue'])
    rig.mgr.start(o.id); rig.arrive()
    assert wait_for(lambda: o.state == DONE)
    pick = next(r for r in rig.mgr.logs.read(o.id) if r.get('skill') == 'pick')
    assert pick['ok'] and pick['retries'] == 1


def test_failure_pauses_and_resume_retries_same_step(rig):
    rig.runner.inject_failure('pick', 3, 'grasp_fail')    # 정책 재시도 1회 → 2번 시도하고 멈춘다 (3번째는 재개 후)
    o = rig.mgr.create(['blue'])
    rig.mgr.start(o.id); rig.arrive()
    assert wait_for(lambda: o.state == PAUSED)
    assert o.plan[o.idx].skill == 'pick' and 'grasp_fail' in o.pause_reason
    failed = [r for r in rig.mgr.logs.read(o.id) if r.get('skill') == 'pick']
    assert failed[-1]['ok'] is False and failed[-1]['retries'] == 1
    rig.mgr.resume(o.id)                          # 같은 단계(pick)부터 다시
    assert wait_for(lambda: o.state == PAUSED or o.state == DONE)
    if o.state == PAUSED:                         # 주입된 3번째 실패 → 한 번 더 재개
        rig.mgr.resume(o.id)
        assert wait_for(lambda: o.state == DONE)
    assert [c[0] for c in rig.runner.calls].count('scan') == 1    # 앞 단계는 다시 하지 않는다


def test_on_fail_abort(tmp_path):
    r = Rig(tmp_path, policies={'pick': StepPolicy(timeout_s=2, retries=0, on_fail='abort')})
    r.runner.inject_failure('pick', 1)
    o = r.mgr.create(['blue']); r.mgr.start(o.id); r.arrive()
    assert wait_for(lambda: o.state == FAILED)
    assert r.mgr.logs.read(o.id)[-1]['state'] == FAILED
    r.close()


def test_timeout_is_failure(tmp_path):
    r = Rig(tmp_path, duration=0.5, policies={'default': StepPolicy(timeout_s=0.05, retries=0, on_fail='pause')})
    o = r.mgr.create(['blue']); r.mgr.start(o.id); r.arrive()
    assert wait_for(lambda: o.state == PAUSED)
    assert 'timeout' in o.pause_reason
    r.close()


def test_user_pause_stops_at_step_boundary_and_resumes(tmp_path):
    r = Rig(tmp_path, duration=0.1)
    o = r.mgr.create(['orange', 'blue']); r.mgr.start(o.id); r.arrive()
    assert wait_for(lambda: len(r.runner.calls) >= 2)
    r.mgr.pause(o.id)
    assert wait_for(lambda: o.state == PAUSED)
    time.sleep(0.4)
    n = len(r.runner.calls)
    time.sleep(0.3)
    assert len(r.runner.calls) == n               # 멈춰 있는 동안 새 스킬이 시작되지 않는다
    idx = o.idx
    r.mgr.resume(o.id)
    assert wait_for(lambda: o.state == DONE)
    assert o.idx > idx
    r.close()


def test_estop_interrupts_skill_and_blocks_resume(tmp_path):
    r = Rig(tmp_path, duration=0.4)
    o = r.mgr.create(['blue']); r.mgr.start(o.id); r.arrive()
    assert wait_for(lambda: len(r.runner.calls) >= 1)
    r.store.set_estop(True)                       # 비상 정지: 실행 중 스킬을 즉시 취소하고 일시정지
    assert wait_for(lambda: o.state == PAUSED)
    assert '비상 정지' in o.pause_reason
    step = o.plan[o.idx].id
    with pytest.raises(OrderError) as e:
        r.mgr.resume(o.id)
    assert e.value.code == 409
    r.store.reset()
    r.mgr.resume(o.id)
    assert wait_for(lambda: o.state == DONE)
    # 취소된 단계는 실패로 기록되지 않고 같은 단계부터 다시 했다
    recs = [x for x in r.mgr.logs.read(o.id) if x['event'] == 'step' and x['step'] == step]
    assert len(recs) == 1 and recs[0]['ok']
    r.close()


def test_camera_server_down_pauses_then_resumes(tmp_path):
    r = Rig(tmp_path, duration=0.1)
    r.store.health_timeout_s = 0.3
    stop = threading.Event()
    def beat():
        while not stop.is_set():
            r.heartbeat(); r.store.on_limo_state(r.store.limo.state or 'IDLE'); time.sleep(0.05)
    t = threading.Thread(target=beat, daemon=True); t.start()
    o = r.mgr.create(['blue']); r.mgr.start(o.id); r.arrive()
    assert wait_for(lambda: len(r.runner.calls) >= 1)
    r.store.sim_fail('camera_server', True)       # 카메라 서버가 죽은 것처럼
    assert wait_for(lambda: o.state == PAUSED)
    assert 'camera_server' in o.pause_reason
    r.store.sim_fail('camera_server', False)
    assert wait_for(lambda: not r.store.snapshot()['degraded_servers'] or r.store.snapshot()['degraded_servers'] == [])
    r.mgr.resume(o.id)
    assert wait_for(lambda: o.state == DONE)
    stop.set(); r.close()


def test_abort(tmp_path):
    r = Rig(tmp_path, duration=0.2)
    o = r.mgr.create(['orange', 'blue']); r.mgr.start(o.id); r.arrive()
    assert wait_for(lambda: len(r.runner.calls) >= 1)
    r.mgr.abort(o.id)
    assert wait_for(lambda: o.state == ABORTED)
    assert r.limo_cmds == []                      # 중단했으니 LIMO 를 보내지 않는다 (FR5 가 빠졌는지 모름)
    assert r.store.fr5_clear is False
    r.close()


def test_abort_while_paused(rig):
    rig.runner.inject_failure('pick', 9)
    o = rig.mgr.create(['blue']); rig.mgr.start(o.id); rig.arrive()
    assert wait_for(lambda: o.state == PAUSED)
    rig.mgr.abort(o.id)
    assert wait_for(lambda: o.state == ABORTED)


def test_validation_and_single_active(rig):
    with pytest.raises(OrderError) as e:
        rig.mgr.create([])
    assert e.value.code == 422
    with pytest.raises(OrderError) as e:
        rig.mgr.create(['banana'])
    assert e.value.code == 422
    a = rig.mgr.create(['blue']); b = rig.mgr.create(['red'])
    rig.mgr.start(a.id)
    with pytest.raises(OrderError) as e:
        rig.mgr.start(b.id)
    assert e.value.code == 409


def test_start_requires_servers_and_limo(rig):
    rig.store.health_timeout_s = 0.05
    time.sleep(0.1)
    o = rig.mgr.create(['blue'])
    with pytest.raises(OrderError) as e:
        rig.mgr.start(o.id)
    assert e.value.code == 409


def test_real_mode_runner_not_available(tmp_path):
    r = Rig(tmp_path)
    r.mgr.runner = UnavailableSkillRunner()
    o = r.mgr.create(['blue'])
    with pytest.raises(OrderError) as e:
        r.mgr.start(o.id)
    assert e.value.code == 501
    r.close()


def test_close_lid_step_optional(tmp_path):
    r = Rig(tmp_path, close_lid=True)
    o = r.mgr.create(['blue']); r.mgr.start(o.id); r.arrive()
    assert wait_for(lambda: o.state == DONE)
    assert [c[0] for c in r.runner.calls][-2:] == ['close_lid', 'move_named']
    r.close()


def test_api_flow_and_status(tmp_path):
    r = Rig(tmp_path)
    c = TestClient(create_app(r.store, lambda v: None, limo_cmd=r._limo_cmd, orders=r.mgr, mock_runner=r.runner))
    assert c.post('/orders', json={'fruits': ['banana']}).status_code == 422
    order = c.post('/orders', json={'fruits': ['orange', 'blue'], 'source': 'card'}).json()
    oid = order['id']
    assert order['state'] == 'CREATED' and order['step_total'] == 12
    assert c.post(f'/orders/{oid}/start').json()['state'] == 'RUNNING'
    assert c.post(f'/orders/{oid}/start').status_code == 409
    assert c.get('/status').json()['order']['id'] == oid
    c.post('/mock/fail_next/pick', params={'count': 5, 'reason': 'grasp_fail'})
    r.arrive()
    assert wait_for(lambda: c.get(f'/orders/{oid}').json()['state'] == 'PAUSED')
    assert 'grasp_fail' in c.get('/status').json()['order']['pause_reason']
    r.store.set_estop(True)
    assert c.post(f'/orders/{oid}/resume').status_code == 423     # 비상 정지 중에는 재개 불가
    assert c.post(f'/orders/{oid}/abort').json()['id'] == oid     # 중단은 항상 가능
    assert wait_for(lambda: c.get(f'/orders/{oid}').json()['state'] == 'ABORTED')
    assert any(x['event'] == 'order_finished' for x in c.get(f'/orders/{oid}/log').json())
    assert c.get('/orders/none').status_code == 404
    r.close()


# ---- 과일 순서 바꾸기 ----
ORDER = ['orange', 'lime', 'white', 'blue']


def reorder_api(rig):
    return TestClient(create_app(rig.store, lambda v: None, orders=rig.mgr))


def test_reorder_before_start_rebuilds_plan(rig):
    o = rig.mgr.create(ORDER, 'card')
    new = ['blue', 'orange', 'lime', 'white']
    rig.mgr.reorder(o.id, new, ORDER)
    assert (o.fruits, o.initial_fruits, o.fixed_count) == (new, ORDER, 0)
    assert [s.target for s in o.plan if s.skill == 'insert_skewer'] == new
    assert any(r['event'] == 'reordered' for r in rig.mgr.logs.read(o.id))


@pytest.mark.parametrize('step_id, fixed', [('open_lid', 0), ('1:orange:scan', 1), ('3:white:insert_skewer', 3),
                                            ('release', 4)])
def test_fixed_count_follows_current_step(rig, step_id, fixed):
    o = rig.mgr.create(ORDER, 'card')
    o.idx = [s.id for s in o.plan].index(step_id)
    assert o.fixed_count == fixed


def test_reorder_keeps_started_fruits(rig):
    o = rig.mgr.create(ORDER, 'card')
    o.idx = [s.id for s in o.plan].index('2:lime:pick')
    with pytest.raises(OrderError) as e:
        rig.mgr.reorder(o.id, ['lime', 'orange', 'white', 'blue'], ORDER)
    assert e.value.code == 409
    rig.mgr.reorder(o.id, ['orange', 'lime', 'blue', 'white'], ORDER)
    assert o.plan[o.idx].id == '2:lime:pick'


@pytest.mark.parametrize('fruits, base, code', [
    (['orange', 'lime', 'white'], ORDER, 422),            # 빼기
    (['orange', 'lime', 'white', 'red'], ORDER, 422),     # 바꿔치기
    (ORDER, ORDER, 409),                                  # 그대로
    (ORDER[::-1], ORDER[::-1], 409),                      # 보고 있던 순서가 다름
])
def test_reorder_rejects(rig, fruits, base, code):
    o = rig.mgr.create(ORDER, 'card')
    with pytest.raises(OrderError) as e:
        rig.mgr.reorder(o.id, fruits, base)
    assert e.value.code == code and o.fruits == ORDER


def test_reorder_while_running_changes_what_is_executed(rig):
    o = rig.mgr.create(['orange', 'lime', 'white'], 'card')
    rig.mgr.start(o.id)                                    # LIMO 도착을 기다리는 중
    rig.mgr.reorder(o.id, ['white', 'orange', 'lime'], ['orange', 'lime', 'white'])
    rig.arrive()
    assert wait_for(lambda: o.state == DONE)
    inserted = [r['target'] for r in rig.mgr.logs.read(o.id) if r.get('skill') == 'insert_skewer']
    assert inserted == ['white', 'orange', 'lime']
    with pytest.raises(OrderError):
        rig.mgr.reorder(o.id, ['orange', 'white', 'lime'], o.fruits)


def test_reorder_api_is_blocked_during_estop(rig):
    o = rig.mgr.create(ORDER, 'card')
    client = reorder_api(rig)
    body = {'fruits': ORDER[::-1], 'base': ORDER}
    rig.store.set_estop(True)
    assert client.post(f'/orders/{o.id}/reorder', json=body).status_code == 423
    rig.store.set_estop(False)
    r = client.post(f'/orders/{o.id}/reorder', json=body)
    assert r.status_code == 200 and r.json()['fruits'] == ORDER[::-1] and r.json()['fixed_count'] == 0
    assert client.post('/orders/none/reorder', json=body).status_code == 404


def test_external_order_reorders_only_untaken_fruits(rig):
    a, b, c = FRUITS[:3]
    order = rig.mgr.create_external([a, b, c])
    assert order.state == 'RUNNING' and order.fixed_count == 0
    assert rig.mgr.claim_next(order.id, 0) == a and order.fixed_count == 1
    rig.mgr.reorder(order.id, [a, c, b], [a, b, c])
    assert rig.mgr.claim_next(order.id, 0) == a          # 같은 번호를 다시 물으면 같은 과일
    assert rig.mgr.claim_next(order.id, 1) == c
    with pytest.raises(OrderError):
        rig.mgr.reorder(order.id, [a, b, c], [a, c, b])  # 가져간 과일은 못 바꾼다
    rig.mgr.pause(order.id)
    assert order.state == 'PAUSED'
    rig.mgr.resume(order.id)
    assert rig.mgr.claim_next(order.id, 2) == b and rig.mgr.claim_next(order.id, 3) is None
    assert rig.mgr.close_external(order.id, True).state == 'DONE'
    assert rig.limo_cmds == []


def test_new_external_order_replaces_unclosed_one(rig):
    first = rig.mgr.create_external(FRUITS[:2])
    second = rig.mgr.create_external(FRUITS[:2])
    assert (first.state, second.state) == ('ABORTED', 'RUNNING')
    with pytest.raises(OrderError):
        rig.mgr.claim_next(first.id, 0)
