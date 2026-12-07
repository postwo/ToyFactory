"""작업 상태 머신 (6단계). 하나의 주문 = 하나의 작업.

흐름 (새 계획 M1, LIMO 도착부터):
  wait_arrival → detect_box → open_lid → [과일마다: scan → pick → reinspect → insert_skewer] → close_lid(선택) → release
  release: FR5 가 작업 영역에서 빠짐 → 인터록(fr5_clear) 해제 → LIMO 복귀 → 완료

규칙:
  - 단계마다 타임아웃·재시도·실패 시 정책(pause: 사람 호출 / abort: 중단)을 설정(YAML)으로 둔다.
  - 과일 순서는 아직 시작하지 않은 과일끼리만 바꿀 수 있다 (더하거나 빼지 않는다).
  - 일시정지는 단계 경계에서 멈추고, 비상 정지·서버 끊김은 실행 중인 스킬을 즉시 취소한 뒤 같은 단계부터 다시 시작한다.
  - LIMO 가 도착(DOCKED)하기 전에는 FR5 가 박스에 접근하지 않고, FR5 가 빠졌다고 보고하기 전에는 LIMO 가 출발하지 않는다.
  - 모든 단계 결과(성공/실패, 오차 mm, 재시도, 소요 시간, 인식 FPS)를 JSON Lines 로 남긴다.
  - 스킬 실행은 skills.SkillRunner 로 분리해서 RL 정책 등으로 바꿀 수 있다.
"""
import itertools
import logging
import threading
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Sequence

from glr_main_server import state_events
from glr_main_server.order_log import OrderLog
from glr_main_server.skills import SkillResult, SkillRunner
from glr_main_server.state import StatusStore

log = logging.getLogger('main_server.orders')

CREATED, RUNNING, PAUSED, DONE, FAILED, ABORTED = 'CREATED', 'RUNNING', 'PAUSED', 'DONE', 'FAILED', 'ABORTED'
ACTIVE = (RUNNING, PAUSED)
LIMO_STEPS = ('wait_arrival', 'release')   # 이 단계에서만 LIMO 연결이 필수
REORDERABLE = (CREATED, RUNNING, PAUSED)   # 이 상태에서만 남은 과일의 순서를 바꿀 수 있다


class OrderError(Exception):
    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code, self.message = code, message


@dataclass(frozen=True)
class StepPolicy:
    timeout_s: float = 30.0
    retries: int = 1
    on_fail: str = 'pause'      # pause: 사람이 보고 재개/중단, abort: 바로 중단


@dataclass(frozen=True)
class StepDef:
    id: str          # 주문 안에서 유일 (예: 2:blue:pick)
    kind: str        # wait_arrival | skill | release
    skill: str       # 정책을 찾는 이름 (wait_arrival, detect_box, pick, release ...)
    target: str = ''


def build_plan(fruits: list[str], close_lid: bool) -> list[StepDef]:
    plan = [StepDef('wait_arrival', 'wait_arrival', 'wait_arrival'),
            StepDef('detect_box', 'skill', 'detect_box'),
            StepDef('open_lid', 'skill', 'open_lid')]
    for i, fruit in enumerate(fruits, 1):
        for skill in ('scan', 'pick', 'reinspect', 'insert_skewer'):
            plan.append(StepDef(f'{i}:{fruit}:{skill}', 'skill', skill, fruit))
    if close_lid:
        plan.append(StepDef('close_lid', 'skill', 'close_lid'))
    plan.append(StepDef('release', 'release', 'release'))
    return plan


@dataclass
class Order:
    id: str
    fruits: list[str]
    source: str
    plan: list[StepDef]
    state: str = CREATED
    idx: int = 0
    pause_reason: str = ''
    created_at: float = field(default_factory=time.time)
    initial_fruits: list[str] = field(default_factory=list)   # 만들 때의 순서 ("카드대로" 되돌리기)
    external: bool = False      # 로봇 프로그램(꼬치 실행)이 직접 진행하는 주문. 이 서버는 순서와 진행만 맡는다
    taken: int = 0              # external: 로봇이 가져간 과일 수 (다 꽂은 것과 지금 다루는 것)

    def __post_init__(self) -> None:
        self.initial_fruits = self.initial_fruits or list(self.fruits)

    @property
    def fixed_count(self) -> int:
        """앞에서부터 순서를 바꿀 수 없는 과일 수: 다 꽂은 것과 지금 다루는 것."""
        later = self.plan[self.idx:]
        if later and later[0].target:                      # 과일 단계 "2:kiwi:pick"
            return int(later[0].id.split(':', 1)[0])
        return 0 if any(s.target for s in later) else len(self.fruits)

    def view(self) -> dict[str, Any]:
        step = self.plan[self.idx].id if self.idx < len(self.plan) else None
        return {'id': self.id, 'state': self.state, 'fruits': self.fruits, 'source': self.source,
                'step': step, 'step_index': self.idx, 'step_total': len(self.plan),
                'pause_reason': self.pause_reason,
                'fixed_count': self.fixed_count, 'initial_fruits': self.initial_fruits}


class OrderManager:
    def __init__(self, store: StatusStore, runner: SkillRunner, limo_cmd: Callable[[str], None],
                 order_log: OrderLog, policies: dict[str, StepPolicy], known_fruits: list[str],
                 close_lid: bool = False, tick_s: float = 0.05, watch_s: float = 0.2,
                 needs_perception: dict[str, str] | None = None, perception_wait_s: float = 2.0,
                 on_event: Callable[[dict[str, Any]], None] | None = None) -> None:
        self.store, self.runner, self.limo_cmd, self.logs = store, runner, limo_cmd, order_log
        self.policies, self.known_fruits, self.close_lid = policies, known_fruits, close_lid
        self.tick_s, self.watch_s = tick_s, watch_s
        self.on_event = on_event              # 진행 사건(/state_event)을 받는 쪽. 없으면 보내지 않는다
        # 스킬 → 그 스킬이 쓰는 인식 스트림. 그 스트림이 오래됐으면(기본 0.3초 초과) 스킬을 시작하지 않고 잠깐 기다린다.
        self.needs_perception, self.perception_wait_s = dict(needs_perception or {}), perception_wait_s
        self._orders: dict[str, Order] = {}
        self._ids = itertools.count(1)
        self._lock = threading.RLock()
        self._go = threading.Event()          # 켜져 있어야 다음 단계로 간다
        self._interrupt = threading.Event()   # 실행 중인 스킬을 취소한다 (중단·비상 정지·서버 끊김)
        self._abort = threading.Event()
        self._stop = threading.Event()
        self._active: Order | None = None
        self._reported_failure = ''           # 실패를 알린 단계 id. 그 단계가 성공하면 회복을 알린다
        self._threads: list[threading.Thread] = []
        w = threading.Thread(target=self._watch, name='order-watchdog', daemon=True)
        w.start()
        self._threads.append(w)

    # ---------- 정책·로그 ----------
    def policy(self, skill: str) -> StepPolicy:
        return self.policies.get(skill) or self.policies.get('default') or StepPolicy()

    def _log(self, order: Order, record: dict[str, Any]) -> None:
        record = {'ts': datetime.now(timezone.utc).isoformat(timespec='milliseconds'), 'order_id': order.id, **record}
        self.logs.write(order.id, record)

    def _publish(self, order: Order | None) -> None:
        self.store.set_order_view(None if order is None else order.view())

    def _emit(self, events: list[dict[str, Any]]) -> None:
        for item in events if self.on_event else []:
            try:
                self.on_event(item)
            except Exception:                 # 화면 알림이 실패해도 공정은 계속한다
                log.exception('진행 사건 전달 실패: %s', item)

    # ---------- API 쪽 ----------
    def create(self, fruits: list[str], source: str = 'manual', meta: dict[str, Any] | None = None) -> Order:
        if not fruits:
            raise OrderError(422, '과일 순서가 비어 있음')
        bad = [f for f in fruits if f not in self.known_fruits]
        if bad:
            raise OrderError(422, f'알 수 없는 과일: {bad} (가능: {self.known_fruits})')
        with self._lock:
            order = Order(f'o-{datetime.now():%Y%m%d-%H%M%S}-{next(self._ids)}', list(fruits), source,
                          build_plan(fruits, self.close_lid))
            self._orders[order.id] = order
        self._log(order, {'event': 'order_created', 'fruits': fruits, 'source': source, 'steps': len(order.plan),
                          **(meta or {})})
        return order

    # ---------- 밖에서 진행하는 주문 ----------
    def create_external(self, fruits: list[str]) -> Order:
        """꼬치 실행이 자기 순서를 올린다. 앞서 닫지 못한 external 주문은 중단 처리한다. 팔·LIMO 에는 명령하지 않는다."""
        if len(set(fruits)) != len(fruits):
            raise OrderError(422, f'같은 과일이 두 번 있음: {fruits}')
        order = self.create(fruits, 'skewer')
        with self._lock:
            for old in self._orders.values():
                if old.external and old.state in ACTIVE:
                    old.state = ABORTED
            order.external, order.state = True, RUNNING
        self._publish(order)
        return order

    def claim_next(self, order_id: str, taken: int) -> str | None:
        """taken 번째(0부터) 과일을 로봇이 가져간다. 같은 번호를 다시 물으면 같은 과일을 준다. 다 가져갔으면 None."""
        order = self.get(order_id)
        with self._lock:
            if not order.external or order.state not in ACTIVE:
                raise OrderError(409, f'가져갈 수 없는 주문: {order.state}')
            if taken not in (order.taken - 1, order.taken) or taken < 0:
                raise OrderError(409, f'순번이 맞지 않음 (서버 {order.taken}, 요청 {taken})')
            if taken >= len(order.fruits):
                return None
            fruit = order.fruits[taken]
            if taken == order.taken:
                order.taken += 1
                order.idx = next(i for i, s in enumerate(order.plan) if s.id == f'{order.taken}:{fruit}:scan')
        self._log(order, {'event': 'fruit_taken', 'fruit': fruit, 'number': taken + 1})
        self._publish(order)
        return fruit

    def close_external(self, order_id: str, ok: bool, reason: str = '') -> Order:
        order = self.get(order_id)
        with self._lock:
            if not order.external:
                raise OrderError(409, '로봇 프로그램이 진행하는 주문이 아님')
            if order.state not in ACTIVE:
                return order
            order.state, order.pause_reason = (DONE if ok else ABORTED), ''
            if ok:
                order.idx = len(order.plan)
        self._log(order, {'event': 'order_closed', 'ok': ok, 'reason': reason})
        self._publish(order)
        return order

    def get(self, order_id: str) -> Order:
        with self._lock:
            if order_id not in self._orders:
                raise OrderError(404, f'없는 주문: {order_id}')
            return self._orders[order_id]

    def list(self) -> list[dict[str, Any]]:
        with self._lock:
            return [o.view() for o in self._orders.values()]

    def reorder(self, order_id: str, fruits: Sequence[str], base: Sequence[str]) -> Order:
        """남은 과일의 순서를 바꾼다. base 는 요청자가 보고 있던 순서이고, 그 사이 바뀌었으면 거절한다."""
        order = self.get(order_id)
        fruits, base = [*fruits], [*base]
        with self._lock:                       # 실행 스레드가 다음 단계로 넘어가는 것과 겹치지 않게 한다
            if order.state not in REORDERABLE:
                raise OrderError(409, f'순서를 바꿀 수 없는 상태: {order.state}')
            if base != order.fruits:
                raise OrderError(409, '그 사이 순서가 바뀜. 다시 요청해야 함')
            if Counter(fruits) != Counter(order.fruits):
                raise OrderError(422, '과일을 더하거나 뺄 수 없고 순서만 바꿀 수 있음')
            fixed = order.fixed_count
            if fruits[:fixed] != order.fruits[:fixed]:
                raise OrderError(409, f'앞의 과일 {fixed}개는 이미 꽂았거나 작업 중이라 바꿀 수 없음')
            if fruits == order.fruits:
                raise OrderError(409, '바뀌는 순서가 없음')
            # 앞부분 단계가 그대로이므로 idx 는 옮기지 않는다
            order.fruits, order.plan = fruits, build_plan(fruits, self.close_lid)
            running = order is self._active
        self._log(order, {'event': 'reordered', 'before': base, 'after': fruits, 'fixed_count': fixed})
        if running:
            self._publish(order)
        return order

    def start(self, order_id: str) -> Order:
        order = self.get(order_id)
        with self._lock:
            if not self.runner.available:
                raise OrderError(501, '실제 스킬 실행기가 아직 연결되지 않음 (8단계). mock 모드에서만 시작할 수 있음')
            if self._active is not None and self._active.state in ACTIVE:
                raise OrderError(409, f'다른 주문이 진행 중: {self._active.id}')
            if order.state != CREATED:
                raise OrderError(409, f'시작할 수 없는 상태: {order.state}')
            reason = self._block_reason(None)
            if reason:
                raise OrderError(409, reason)
            self._abort.clear(); self._interrupt.clear(); self._go.set()
            order.state = RUNNING
            self._active = order
        self._log(order, {'event': 'order_started'})
        self._publish(order)
        t = threading.Thread(target=self._run, args=(order,), name=f'order-{order.id}', daemon=True)
        t.start()
        self._threads.append(t)
        return order

    def pause(self, order_id: str, reason: str = '사용자 요청') -> Order:
        order = self.get(order_id)
        with self._lock:
            if order.state != RUNNING:
                raise OrderError(409, f'진행 중인 주문만 일시정지할 수 있음 (현재 {order.state})')
            if order.external:      # 팔은 로봇 프로그램이 같은 명령을 받아 멈추고 알린다. 여기서는 상태만 바꾼다
                order.state, order.pause_reason = PAUSED, reason
                self._publish(order)
                return order
            self._pause(order, reason, interrupt=False)
        return order

    def resume(self, order_id: str) -> Order:
        order = self.get(order_id)
        with self._lock:
            if order.state != PAUSED:
                raise OrderError(409, f'일시정지 상태만 재개할 수 있음 (현재 {order.state})')
            if order.external:
                order.state, order.pause_reason = RUNNING, ''
                self._publish(order)
                return order
            reason = self._block_reason(order)
            if reason:
                raise OrderError(409, reason)
            order.state, order.pause_reason = RUNNING, ''
            self._interrupt.clear(); self._go.set()
        self._log(order, {'event': 'resumed', 'step': order.plan[order.idx].id})
        self._emit(state_events.resumed())
        self._publish(order)
        return order

    def abort(self, order_id: str) -> Order:
        order = self.get(order_id)
        with self._lock:
            if order.state not in ACTIVE:
                raise OrderError(409, f'진행 중인 주문만 중단할 수 있음 (현재 {order.state})')
            if order.external:      # 로봇 프로그램은 다음 과일을 받지 못해 멈춘다
                order.state = ABORTED
                self._publish(order)
                return order
            self._abort.set(); self._interrupt.set(); self._go.set()   # 대기 중인 작업 스레드를 깨운다
        return order

    def shutdown(self) -> None:
        self._stop.set(); self._abort.set(); self._interrupt.set(); self._go.set()
        for t in self._threads:
            t.join(timeout=2.0)

    # ---------- 내부: 일시정지 ----------
    def _pause(self, order: Order, reason: str, interrupt: bool, announce: bool = True) -> None:
        if order.state != RUNNING:
            return
        order.state, order.pause_reason = PAUSED, reason
        self._go.clear()
        if interrupt:
            self._interrupt.set()
        log.warning('주문 %s 일시정지: %s', order.id, reason)
        if announce:
            self._emit(state_events.paused(bool(self.store.snapshot()['estop'])))
        self._log(order, {'event': 'paused', 'step': order.plan[order.idx].id if order.idx < len(order.plan) else None,
                          'reason': reason, 'interrupted': interrupt})
        self._publish(order)

    def _block_reason(self, order: Order | None) -> str:
        """지금 진행하면 안 되는 이유. 없으면 빈 문자열."""
        snap = self.store.snapshot()
        if snap['estop']:
            return '비상 정지 중'
        if snap['commands_locked']:
            return f"명령 잠금: {snap['lock_reason']}"
        down = [n for n in snap['degraded_servers'] if n != 'limo']
        if down:
            return f'서버 끊김: {down}'
        step = order.plan[order.idx] if order is not None and order.idx < len(order.plan) else None
        if (step is None or step.kind in LIMO_STEPS) and 'limo' in snap['degraded_servers']:
            return 'LIMO 연결 끊김'
        return ''

    def _watch(self) -> None:
        while not self._stop.wait(self.watch_s):
            with self._lock:
                order = self._active
                if order is None or order.state != RUNNING:
                    continue
                reason = self._block_reason(order)
                if reason:
                    self._pause(order, reason, interrupt=True)

    # ---------- 내부: 실행 ----------
    def _run(self, order: Order) -> None:
        try:
            while order.idx < len(order.plan) and not self._abort.is_set():
                if not self._go.wait(self.tick_s):
                    continue                      # 일시정지 중: 재개나 중단을 기다린다
                if self._abort.is_set() or self._stop.is_set():
                    break
                step = order.plan[order.idx]
                self._emit(state_events.step_started(order.plan, step))
                res = self._exec(order, step)
                if res.cancelled:
                    continue                      # 인터록·일시정지로 멈춤: 재개되면 같은 단계부터
                if res.ok:
                    self._emit(state_events.step_succeeded(order.plan, step, recovered=self._reported_failure == step.id))
                    with self._lock:
                        order.idx += 1
                    self._publish(order)
                    continue
                if self.policy(step.skill).on_fail == 'abort':
                    with self._lock:
                        order.state = FAILED
                    break
                failure = state_events.step_failed(order.plan, step)
                self._emit(failure or [])
                self._reported_failure = step.id if failure else ''
                with self._lock:                   # 사람이 보고 재개(같은 단계 재시도)하거나 중단한다
                    # 따로 알린 실패는 '작업자 정지' 로 덮어 보내지 않는다.
                    self._pause(order, f'{step.id} 실패: {res.reason}', interrupt=False, announce=failure is None)
        finally:
            with self._lock:
                if order.idx >= len(order.plan):
                    order.state = DONE
                elif order.state != FAILED:
                    order.state = ABORTED
                final = order.state
                order.pause_reason = order.pause_reason if final != DONE else ''
                self._active = None
            self._log(order, {'event': 'order_finished', 'state': final, 'steps_done': order.idx, 'steps_total': len(order.plan)})
            self._publish(order)

    def _exec(self, order: Order, step: StepDef) -> SkillResult:
        pol = self.policy(step.skill)
        t0 = time.monotonic()
        retries, res = 0, SkillResult(False, reason='시작 안 함')
        for attempt in range(pol.retries + 1):
            if attempt:
                retries += 1
                log.warning('%s 재시도 %d/%d (%s)', step.id, attempt, pol.retries, res.reason)
            res = self._attempt(order, step, pol)
            if res.cancelled or res.ok:
                break
        if res.cancelled:
            return res
        cam = self.store.snapshot()['servers']['camera_server']
        fps = self.store.perception.fps('detections') or cam['rate_hz']   # 실제 수신 FPS 가 있으면 그것을 쓴다
        self._log(order, {'event': 'step', 'step': step.id, 'skill': step.skill, 'target': step.target,
                          'ok': res.ok, 'error_mm': res.error_mm, 'retries': retries,
                          'duration_s': round(time.monotonic() - t0, 3), 'reason': res.reason,
                          'camera_fps': round(fps, 1), 'failure_video': None})
        return res

    def _attempt(self, order: Order, step: StepDef, pol: StepPolicy) -> SkillResult:
        if step.kind == 'wait_arrival':
            return self._wait_arrival(pol)
        if step.kind == 'release':
            return self._release(order, pol)
        stream = self.needs_perception.get(step.skill)
        if stream:   # 인식 결과가 오래되면 제어는 쓰지 않는다: 새 결과를 잠깐 기다리고, 안 오면 실패로 본다
            got = self._wait_for(lambda: self.store.perception.is_fresh(stream), self.perception_wait_s,
                                 f'인식({stream}) 대기')
            if got.cancelled:
                return got
            if not got.ok:
                age = self.store.perception.age(stream)
                return SkillResult(False, reason=f'perception_stale: {stream} ' +
                                   ('없음' if age is None else f'{age:.2f}s 지남'))
        return self.runner.run(step.skill, step.target, self._interrupt, pol.timeout_s)

    def _wait_for(self, cond: Callable[[], bool], timeout_s: float, what: str) -> SkillResult:
        end = time.monotonic() + timeout_s
        while time.monotonic() < end:
            if self._interrupt.is_set():
                return SkillResult(False, cancelled=True, reason='cancelled')
            if cond():
                return SkillResult(True)
            time.sleep(self.tick_s)
        return SkillResult(False, reason=f'timeout: {what}')

    def _wait_arrival(self, pol: StepPolicy) -> SkillResult:
        """LIMO 가 정지 완료(DOCKED)를 보고하기 전에는 FR5 가 박스에 접근하지 않는다."""
        res = self._wait_for(lambda: self.store.limo_state() == 'DOCKED', pol.timeout_s, 'LIMO 도착(DOCKED) 대기')
        if res.ok:
            self.store.set_fr5_clear(False)       # 이제 FR5 가 작업 영역에 들어간다
            arr = self.store.snapshot()['servers']['limo']['arrival'] or {}
            res.error_mm = abs(arr['x_mm']) if arr.get('measured') else None
        return res

    def _release(self, order: Order, pol: StepPolicy) -> SkillResult:
        """FR5 가 start 로 빠짐 → 인터록 해제 → LIMO 복귀 명령 → LIMO 가 출발선에 돌아올 때까지 대기."""
        if self.store.limo_state() == 'DOCKED':   # 재개된 경우 이미 복귀 중이면 건너뛴다
            res = self.runner.run('move_named', 'start', self._interrupt, pol.timeout_s)
            if not res.ok:
                return res
            self.store.set_fr5_clear(True)        # FR5 가 작업 영역에서 빠졌다고 보고
            self.limo_cmd('return')
        left = self._wait_for(lambda: self.store.limo_state() in ('REVERSING', 'IDLE'), pol.timeout_s, 'LIMO 복귀 시작 대기')
        if not left.ok:
            return left
        return self._wait_for(lambda: self.store.limo_state() == 'IDLE', pol.timeout_s, 'LIMO 복귀 완료 대기')
