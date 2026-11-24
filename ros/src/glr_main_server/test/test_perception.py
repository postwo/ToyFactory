"""중앙 서버의 인식 연동 시험: 캐시, 오래됨 판정, 상태 머신의 인식 대기, /perception/latest, 카드로 주문 생성."""
import threading
import time

import pytest
from fastapi.testclient import TestClient
from test_state_machine import Rig, wait_for

from glr_main_server.api import create_app
from glr_main_server.perception_cache import PerceptionCache
from glr_main_server.state_machine import DONE, PAUSED


def test_cache_fresh_then_stale():
    c = PerceptionCache(max_age_s=0.1)
    assert c.get('detections')['stale'] and c.get('detections')['data'] is None   # 한 번도 못 받음
    assert not c.is_fresh('detections') and c.age('detections') is None
    c.update('detections', {'detections': []}, stamp=1.0)
    g = c.get('detections')
    assert not g['stale'] and g['data'] == {'detections': []} and g['stamp'] == 1.0
    time.sleep(0.15)
    assert c.get('detections')['stale'] and not c.is_fresh('detections')


def test_cache_per_stream_limit():
    c = PerceptionCache(max_age_s=0.05, limits={'card_order': 5.0})
    c.update('card_order', {'fruits': ['blue'], 'confidence': 0.9})
    c.update('detections', {})
    time.sleep(0.1)
    assert c.is_fresh('card_order') and not c.is_fresh('detections')


def test_cache_fps():
    c = PerceptionCache()
    assert c.fps() == 0.0
    for _ in range(11):
        c.update('detections', {})
        time.sleep(0.05)
    assert 15 < c.fps() < 25                     # 약 20 Hz
    time.sleep(1.1)
    assert c.fps() == 0.0                        # 끊기면 0


class Feeder:
    """가짜 카메라 서버: 인식을 주기적으로 캐시에 넣는다. stop()/start() 로 인식이 끊긴 상황을 만든다."""

    def __init__(self, store, hz=50):
        self.store, self.period, self.on = store, 1.0 / hz, True
        self._stop = threading.Event()
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        while not self._stop.is_set():
            if self.on:
                c = self.store.perception
                c.update('detections', {'detections': []}); c.update('box_pose', {'valid': True})
                self.store.on_health('camera_server', 0, 30.0, 5.0, True, ''); self.store.on_health('control', 0, 1, 0, True, '')
            time.sleep(self.period)

    def close(self):
        self._stop.set()


NEEDS = {'detect_box': 'box_pose', 'scan': 'detections', 'pick': 'detections',
         'reinspect': 'detections', 'insert_skewer': 'detections'}


def test_order_runs_when_perception_is_fresh(tmp_path):
    r = Rig(tmp_path, needs_perception=NEEDS, perception_wait_s=0.5)
    r.store.perception.max_age_s = 0.3
    f = Feeder(r.store)
    o = r.mgr.create(['blue']); r.mgr.start(o.id); r.arrive()
    assert wait_for(lambda: o.state == DONE)
    steps = [x for x in r.mgr.logs.read(o.id) if x['event'] == 'step']
    assert steps[-2]['camera_fps'] > 10          # 로그의 FPS 는 실제 수신 FPS
    f.close(); r.close()


def test_stale_perception_blocks_skill_and_pauses(tmp_path):
    r = Rig(tmp_path, needs_perception=NEEDS, perception_wait_s=0.2)
    r.store.perception.max_age_s = 0.15
    f = Feeder(r.store)
    f.on = False                                  # 인식이 전혀 안 옴 (heartbeat 는 직접 넣어 둔다)
    time.sleep(0.3)                               # 마지막 인식이 오래된 것이 될 때까지 (max_age 0.15 s)
    r.heartbeat()
    o = r.mgr.create(['blue']); r.mgr.start(o.id); r.arrive()
    assert wait_for(lambda: o.state == PAUSED)
    assert 'perception_stale' in o.pause_reason and 'box_pose' in o.pause_reason
    assert r.runner.calls == []                  # 오래된 인식으로는 스킬을 시작하지 않았다
    f.on = True                                  # 인식이 돌아오면 재개해서 끝낸다
    r.mgr.resume(o.id)
    assert wait_for(lambda: o.state == DONE)
    f.close(); r.close()


def test_perception_dropout_mid_run_fails_next_step(tmp_path):
    r = Rig(tmp_path, duration=0.1, needs_perception=NEEDS, perception_wait_s=0.2)
    r.store.perception.max_age_s = 0.15
    f = Feeder(r.store)
    o = r.mgr.create(['blue']); r.mgr.start(o.id); r.arrive()
    assert wait_for(lambda: len(r.runner.calls) >= 1)
    f.on = False
    assert wait_for(lambda: o.state == PAUSED)
    assert 'perception_stale' in o.pause_reason
    f.close(); r.close()


def make_api(tmp_path, card_limit=5.0):
    r = Rig(tmp_path)
    r.store.perception.limits['card_order'] = card_limit
    c = TestClient(create_app(r.store, lambda v: None, limo_cmd=r._limo_cmd, orders=r.mgr, mock_runner=r.runner))
    return r, c


def test_api_perception_latest_and_status(tmp_path):
    r, c = make_api(tmp_path)
    body = c.get('/perception/latest').json()
    assert body['streams']['detections']['stale'] and body['streams']['detections']['data'] is None
    r.store.perception.update('detections', {'detections': [{'class': 'blue'}]}, stamp=12.5)
    body = c.get('/perception/latest').json()
    d = body['streams']['detections']
    assert not d['stale'] and d['data']['detections'][0]['class'] == 'blue' and d['stamp'] == 12.5
    assert c.get('/status').json()['perception']['detections']['stale'] is False
    r.close()


def test_order_from_card(tmp_path):
    r, c = make_api(tmp_path)
    assert c.post('/orders', json={'source': 'card'}).status_code == 409       # 카드 인식 결과 없음
    assert c.post('/orders', json={'source': 'manual'}).status_code == 422     # fruits 도 없음
    r.store.perception.update('card_order', {'fruits': ['orange', 'blue', 'red'], 'confidence': 0.97})
    o = c.post('/orders', json={'source': 'card'}).json()
    assert o['fruits'] == ['orange', 'blue', 'red'] and o['source'] == 'card'
    created = next(x for x in r.mgr.logs.read(o['id']) if x['event'] == 'order_created')
    assert created['card_confidence'] == 0.97
    r.store.perception.update('card_order', {'fruits': ['banana'], 'confidence': 0.5})
    assert c.post('/orders', json={'source': 'card'}).status_code == 422       # 알 수 없는 과일
    r.close()


def test_order_from_stale_card(tmp_path):
    r, c = make_api(tmp_path, card_limit=0.05)
    r.store.perception.update('card_order', {'fruits': ['blue'], 'confidence': 0.9})
    time.sleep(0.1)
    resp = c.post('/orders', json={'source': 'card'})
    assert resp.status_code == 409 and '오래됨' in resp.json()['detail']
    r.close()
