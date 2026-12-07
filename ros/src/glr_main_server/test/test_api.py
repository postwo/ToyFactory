"""ROS 없이 API 만 시험한다 (가짜 estop 발행 함수 사용)."""
import math
import time

import pytest
from fastapi.testclient import TestClient

from glr_main_server.api import create_app
from glr_main_server.state import StatusStore


def make(mock=True, timeout=0.3):
    store = StatusStore(mock=mock, health_timeout_s=timeout,
                        domains={'limo': 10, 'control': 11},
                        ai_server_url='http://localhost:8001', instance_id='me')
    sent: list[bool] = []
    return store, sent, TestClient(create_app(store, sent.append, push_interval_s=0.05))


def beat(store, name='control'):
    store.on_health(name, 0, 1.0, 0.0, True, '')


def test_status_offline_then_online_then_timeout():
    store, _, c = make()
    assert not c.get('/status').json()['servers']['control']['online']
    beat(store)
    assert c.get('/status').json()['servers']['control']['online']
    time.sleep(0.4)
    s = c.get('/status').json()
    assert not s['servers']['control']['online'] and 'control' in s['degraded_servers']


def test_estop_and_reset():
    store, sent, c = make()
    assert c.post('/emergency_stop').json() == {'estop': True}
    assert c.get('/status').json()['estop'] is True and sent == [True]
    assert c.post('/reset').json()['estop'] is False and sent == [True, False]


def test_estop_works_while_locked():
    store, sent, c = make()
    store.on_peer_main('other', 10)
    assert c.get('/status').json()['commands_locked']
    assert c.post('/emergency_stop').status_code == 200 and sent == [True]


def test_lock_released_only_when_peer_gone():
    store, _, c = make(timeout=0.3)
    store.on_peer_main('other', 10)
    assert c.post('/reset').json()['commands_locked'] is True    # 상대가 아직 보임
    time.sleep(0.4)
    assert c.post('/reset').json()['commands_locked'] is False


def test_mock_server_down_simulation():
    store, _, c = make()
    beat(store)
    assert c.post('/mock/server_down/control').json()['simulated_down']
    beat(store)                                    # 무시돼야 한다
    assert not c.get('/status').json()['servers']['control']['online']
    c.post('/mock/server_up/control'); beat(store)
    assert c.get('/status').json()['servers']['control']['online']
    assert c.post('/mock/server_down/nope').status_code == 404


def test_mock_routes_absent_in_real_mode():
    _, _, c = make(mock=False)
    assert c.post('/mock/server_down/control').status_code == 404


def test_ws_status():
    _, _, c = make()
    with c.websocket_connect('/ws/status') as ws:
        assert 'servers' in ws.receive_json()


# ---- LIMO ----
def make_limo():
    store, sent, _ = make()
    store.limo_stations = {'skewer': 'depart', 'kitting': 'return'}
    cmds: list[str] = []
    c = TestClient(create_app(store, sent.append, limo_cmd=cmds.append))
    return store, cmds, c


def test_limo_offline_rejects():
    store, cmds, c = make_limo()
    assert c.post('/limo/goto/skewer').status_code == 503 and cmds == []


def test_limo_depart_needs_interlock_and_idle():
    store, cmds, c = make_limo()
    store.on_limo_state('IDLE')
    assert c.post('/limo/goto/skewer').status_code == 409          # FR5 아직 작업 영역
    assert c.post('/interlock/fr5_clear', json={'value': True}).status_code == 200
    assert c.post('/limo/goto/skewer').json()['action'] == 'depart' and cmds == ['depart']
    store.on_limo_state('DRIVING')
    assert c.post('/limo/goto/skewer').status_code == 409          # IDLE 아님


def test_limo_return_only_when_docked_and_arrival_recorded():
    store, cmds, c = make_limo()
    store.on_limo_state('DRIVING')
    assert c.post('/limo/goto/kitting').status_code == 409
    store.on_station(4, 0.004, 0.07, math.pi + 0.02)
    store.on_limo_state('DOCKED')
    arr = c.get('/status').json()['servers']['limo']['arrival']
    assert arr['measured'] and arr['x_mm'] == 4.0 and arr['within_tolerance']
    assert c.post('/limo/goto/kitting').status_code == 200 and cmds == ['return']


@pytest.mark.parametrize('yaw, error_deg, ok', [
    (-3.1325, 0.52, True), (3.116, -1.47, True),      # 정면은 ±180° 양쪽으로 나온다
    (math.pi - 0.2, -11.46, False), (0.0, -180.0, False),
])
def test_arrival_yaw_is_measured_from_facing_the_marker(yaw, error_deg, ok):
    store, _, c = make_limo()
    store.on_station(4, 0.0, 0.22, yaw)
    store.on_limo_state('DOCKED')
    arr = c.get('/status').json()['servers']['limo']['arrival']
    assert arr['yaw_deg'] == pytest.approx(error_deg, abs=0.05) and arr['within_tolerance'] is ok


def test_arrival_out_of_tolerance():
    store, _, c = make_limo()
    store.on_station(4, 0.050, 0.07, math.pi)
    store.on_limo_state('DOCKED')
    assert not c.get('/status').json()['servers']['limo']['arrival']['within_tolerance']


def test_limo_commands_rejected_when_estop_or_unknown_station():
    store, cmds, c = make_limo()
    store.on_limo_state('IDLE'); store.set_fr5_clear(True)
    assert c.post('/limo/goto/nowhere').status_code == 404
    store.set_estop(True)
    assert c.post('/limo/goto/skewer').status_code == 423 and cmds == []


def test_limo_timeout_marks_degraded():
    store, _, c = make_limo()
    store.health_timeout_s = 0.2
    store.on_limo_state('IDLE')
    assert 'limo' not in c.get('/status').json()['degraded_servers']
    time.sleep(0.3)
    s = c.get('/status').json()
    assert 'limo' in s['degraded_servers'] and s['servers']['limo']['state'] is None
