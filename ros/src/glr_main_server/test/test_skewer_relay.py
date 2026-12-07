"""키팅 끝 -> LIMO 출발 -> 도착 -> 꼬치 시작 -> 복귀 중계 시험 (ROS 없이)."""
import json
import math

from glr_main_server.skewer_relay import AT_STATION, DRIVING, IDLE, KIT_DONE, RETURNING, SkewerRelay
from glr_main_server.state import StatusStore


class Rig:
    def __init__(self):
        self.now = 1000.0
        self.store = StatusStore(mock=True, health_timeout_s=1e9, domains={'limo': 10, 'control': 11},
                                 ai_server_url='x', instance_id='me')
        self.cmds, self.events, self.sent = [], [], []
        self.relay = SkewerRelay(self.store, self.cmds.append, self.events.append,
                                 lambda key, body: self.sent.append((key, body)), clock=lambda: self.now)
        self.limo('IDLE')

    def limo(self, state):
        self.store.on_limo_state(state)

    def complete(self, age=0.0):
        self.relay.on_kitbox_complete(json.dumps({'event': 'complete', 'stamp': self.now - age}))

    def clear(self, phase):
        self.relay.on_arm_clear(json.dumps({'phase': phase}))

    def codes(self):
        return [e['code'] for e in self.events]


def test_full_chain_in_order():
    r = Rig()
    r.complete()
    assert r.relay.phase == KIT_DONE and r.cmds == []            # 팔이 빠지기 전에는 출발하지 않는다
    r.clear('kitting')
    assert r.relay.phase == DRIVING and r.cmds == ['depart'] and r.store.fr5_clear is True
    r.limo('DRIVING'); r.relay.tick()
    assert r.relay.phase == DRIVING and not [s for s in r.sent if s[0] == 'start']
    r.limo('DOCKED'); r.relay.tick()
    assert r.relay.phase == AT_STATION and r.store.fr5_clear is False
    assert [s[0] for s in r.sent if s[0] == 'start'] == ['start']
    r.clear('skewer')
    assert r.relay.phase == RETURNING and r.cmds == ['depart', 'return'] and r.store.fr5_clear is True
    r.limo('REVERSING'); r.relay.tick()
    assert not [s for s in r.sent if s[0] == 'limo_home']
    r.limo('IDLE'); r.relay.tick()
    assert r.relay.phase == IDLE and [s for s in r.sent if s[0] == 'limo_home']
    assert r.codes() == ['DRIVING', 'ARRIVED']


def test_old_or_repeated_completion_is_ignored():
    r = Rig()
    r.complete(age=3600)                       # 서버가 다시 켜질 때 지난 값이 다시 온다
    assert r.relay.phase == IDLE
    r.complete()
    r.clear('abort')
    r.complete()                               # 같은 stamp 는 한 번만
    assert r.relay.phase == IDLE


def test_arm_clear_out_of_order_is_ignored():
    r = Rig()
    r.clear('kitting')                         # 키팅 완료 전
    r.clear('skewer')
    assert r.relay.phase == IDLE and r.cmds == []


def test_will_not_depart_if_limo_not_idle_or_estop():
    r = Rig()
    r.limo('DOCKED'); r.complete(); r.clear('kitting')
    assert r.cmds == [] and r.events[-1]['stop_code'] == 'LIMO_CANNOT_DEPART' and r.relay.phase == IDLE
    r2 = Rig()
    r2.store.set_estop(True); r2.complete(); r2.clear('kitting')
    assert r2.cmds == [] and r2.events[-1]['stop_code'] == 'LIMO_CANNOT_DEPART'


def test_bad_parking_does_not_start_skewer():
    r = Rig()
    r.store.on_station(4, 0.2, 0.0, math.pi)       # x 200 mm: 허용 20 mm 밖
    r.complete(); r.clear('kitting'); r.limo('DOCKED'); r.relay.tick()
    assert r.events[-1]['stop_code'] == 'LIMO_PARK_OUT_OF_TOLERANCE' and r.relay.phase == IDLE
    assert not [s for s in r.sent if s[0] == 'start']


def test_timeouts_and_estop_reset():
    r = Rig()
    r.complete(); r.clear('kitting')
    r.now += 241; r.relay.tick()
    assert r.cmds[-1] == 'stop' and r.events[-1]['stop_code'] == 'LIMO_NOT_ARRIVED' and r.relay.phase == IDLE
    r.now += 1; r.complete(); r.limo('IDLE'); r.clear('kitting')
    r.store.set_estop(True); r.relay.tick()
    assert r.relay.phase == IDLE and r.events[-1]['stop_code'] == 'ESTOP'


def test_second_round_is_reported_as_round_two():
    r = Rig()
    r.complete()
    r.relay.on_arm_clear(json.dumps({'phase': 'kitting', 'round': 2}))
    r.limo('DOCKED'); r.relay.tick()
    assert [e['round'] for e in r.events] == [2, 2]
