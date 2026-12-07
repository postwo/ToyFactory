"""키팅 끝 -> LIMO 출발 -> 도착(ArUco 정차) -> 꼬치 시작 -> 복귀 를 토픽으로 중계한다 (제어 도메인, std_msgs/String JSON).

받는 토픽
  /kitting/kitbox_complete  키트박스 5칸을 다 채웠다 (run_kitting.py). 지난 것(stamp 가 오래됨)은 무시한다.
  /skewer/arm_clear         FR5 쪽이 팔을 LIMO 길 밖으로 뺐다고 알린다 {"phase": "kitting" | "skewer" | "abort"}
보내는 토픽
  /skewer/start             LIMO 가 정차(DOCKED, 마커 오차 허용 안)했으니 꼬치를 시작해도 된다 {"stamp": ...}
  /skewer/limo_home         LIMO 가 출발선(IDLE)으로 돌아왔다 -> FR5 는 시작 자세로 돌아와도 된다
  /skewer/status            진행 설명 (사람이 읽는 용도)
  /state_event              DRIVING, ARRIVED, 문제가 있으면 RUN_STOPPED (대시보드)

순서: IDLE -> KIT_DONE(키팅 끝) -> arm_clear(kitting) 받으면 인터록을 풀고 LIMO 출발 -> DRIVING -> DOCKED 가 되면 인터록을 걸고
      start 발행 -> AT_STATION -> arm_clear(skewer) 받으면 인터록을 풀고 LIMO 복귀 -> RETURNING -> IDLE 이 되면 limo_home 발행.
FR5 가 아직 작업 영역에 있으면(arm_clear 를 못 받으면) LIMO 는 출발하지 않는다. 비상 정지 중이면 모두 멈추고 처음으로 돌아간다.
"""
import json
import logging
import time
from enum import Enum
from typing import Any, Callable

log = logging.getLogger('main_server.skewer')


class Phase(str, Enum):
    IDLE = 'IDLE'
    KIT_DONE = 'KIT_DONE'
    DRIVING = 'DRIVING'
    AT_STATION = 'AT_STATION'
    RETURNING = 'RETURNING'


IDLE, KIT_DONE, DRIVING, AT_STATION, RETURNING = Phase


class SkewerRelay:
    def __init__(self, store, limo_cmd: Callable[[str], None], emit_state: Callable[[dict], None],
                 publish: Callable[[str, dict], None], clock: Callable[[], float] = time.time,
                 complete_max_age_s: float = 1800.0, arrive_timeout_s: float = 240.0,
                 return_timeout_s: float = 240.0) -> None:
        self.store, self.limo_cmd, self.emit_state, self.publish, self.clock = store, limo_cmd, emit_state, publish, clock
        self.complete_max_age_s, self.arrive_timeout_s, self.return_timeout_s = complete_max_age_s, arrive_timeout_s, return_timeout_s
        self.phase: Phase = IDLE
        self._since = 0.0
        self._last_complete = None
        self.round = 1                    # arm_clear(kitting) 이 알려 주는 라운드. 대시보드 사건에 붙인다

    # ---- 내부 ----
    def _go(self, phase: Phase) -> None:
        self.phase, self._since = phase, self.clock()
        log.info('꼬치 중계: %s', phase.value)

    def _say(self, text: str, **extra: Any) -> None:
        self.publish('status', {'phase': self.phase.value, 'text': text, **extra})

    def _stop(self, reason: str, code: str) -> None:
        log.warning('꼬치 중계 중단: %s', reason)
        self.emit_state({'code': 'RUN_STOPPED', 'reason': reason, 'stop_code': code})
        self._say(reason, error=code)
        self._go(IDLE)

    @staticmethod
    def _parse(text: str) -> dict:
        try:
            body = json.loads(text)
            return body if isinstance(body, dict) else {}
        except (TypeError, ValueError):
            return {}

    # ---- 받은 토픽 ----
    def on_kitbox_complete(self, text: str) -> None:
        body = self._parse(text)
        stamp = body.get('stamp')
        if body.get('event') != 'complete' or not isinstance(stamp, (int, float)):
            return
        if self.clock() - stamp > self.complete_max_age_s:
            log.info('지난 키트박스 완료 토픽은 무시합니다 (stamp %s)', stamp)
            return
        if stamp == self._last_complete or self.phase != IDLE:
            return
        self._last_complete = stamp
        self._go(KIT_DONE)
        self._say('키팅 완료. FR5 가 팔을 빼기를 기다립니다.')

    def on_arm_clear(self, text: str) -> None:
        body = self._parse(text)
        kind = body.get('phase')
        # 알림 종류 -> (받을 수 있는 단계, 하는 일)
        handlers = {'kitting': (KIT_DONE, self._depart), 'skewer': (AT_STATION, self._return), 'abort': (None, self._abort)}
        expected, action = handlers.get(kind, (None, None))
        if action is None or (expected is not None and self.phase != expected):
            log.warning('arm_clear(%s) 를 지금(%s) 받을 수 없어 무시합니다', kind, self.phase.value)
            return self._say(f'arm_clear({kind}) 는 {self.phase.value} 에서 받을 수 없어 무시했습니다.', ignored=True)
        if kind == 'kitting':
            self.round = 2 if body.get('round') == 2 else 1
        action()

    def _abort(self) -> None:
        if self.phase != IDLE:
            self._stop('FR5 쪽이 꼬치 작업을 중단했습니다.', 'SKEWER_ABORTED')

    def _blocked(self) -> str | None:
        snap = self.store.snapshot()
        if snap['estop']:
            return '비상 정지 중입니다.'
        if snap['commands_locked']:
            return f"명령이 잠겨 있습니다: {snap['lock_reason']}"
        return None

    def _depart(self) -> None:
        why = self._blocked()
        state = self.store.limo_state()
        if why is None and state != 'IDLE':
            why = 'LIMO 연결이 없거나 출발선(IDLE)이 아닙니다 (현재 %s).' % state
        if why:
            return self._stop(why, 'LIMO_CANNOT_DEPART')
        self.store.set_fr5_clear(True)
        self.limo_cmd('depart')
        self.emit_state({'code': 'DRIVING', 'round': self.round})
        self._go(DRIVING)
        self._say('LIMO 가 출발했습니다.')

    def _return(self) -> None:
        why = self._blocked()
        if why:
            return self._stop(why, 'LIMO_CANNOT_RETURN')
        self.store.set_fr5_clear(True)
        self.limo_cmd('return')
        self._go(RETURNING)
        self._say('LIMO 가 복귀합니다.')

    # ---- 주기적으로 (0.5 초) ----
    def tick(self) -> None:
        if self.phase == IDLE:
            return
        if self.store.snapshot()['estop']:
            return self._stop('비상 정지로 꼬치 중계를 처음으로 되돌립니다.', 'ESTOP')
        waited = self.clock() - self._since
        state = self.store.limo_state()
        if self.phase == DRIVING:
            if state == 'DOCKED':
                arrival = self.store.limo.arrival or {}
                if arrival.get('measured') and not arrival.get('within_tolerance'):
                    return self._stop(f"LIMO 정차 위치가 허용 밖입니다 ({arrival.get('x_mm')} mm, {arrival.get('yaw_deg')}°).",
                                      'LIMO_PARK_OUT_OF_TOLERANCE')
                self.store.set_fr5_clear(False)        # 이제 FR5 가 LIMO 쪽으로 들어간다
                self.emit_state({'code': 'ARRIVED', 'round': self.round})
                self.publish('start', {'stamp': self.clock(), 'arrival': arrival or None})
                self._go(AT_STATION)
                self._say('LIMO 정차 완료. 꼬치를 시작해도 됩니다.')
            elif waited > self.arrive_timeout_s:
                self.limo_cmd('stop')
                self._stop(f'LIMO 가 {self.arrive_timeout_s:.0f} 초 안에 도착하지 않았습니다 (상태 {state}).', 'LIMO_NOT_ARRIVED')
        elif self.phase == RETURNING:
            if state == 'IDLE':
                self.publish('limo_home', {'stamp': self.clock()})
                self._go(IDLE)
                self._say('LIMO 가 출발선에 돌아왔습니다.')
            elif waited > self.return_timeout_s:
                self._stop(f'LIMO 가 {self.return_timeout_s:.0f} 초 안에 돌아오지 않았습니다 (상태 {state}).', 'LIMO_NOT_RETURNED')
