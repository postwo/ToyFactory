"""메인 서버 FastAPI (3단계): /status, /ws/status, 비상 정지, /reset, mock 제어.

주문·상태 머신 API 는 6단계에서 추가한다. 비상 정지는 잠금 상태에서도 항상 동작한다.
"""
import asyncio
from typing import Any, Callable

from fastapi import Body, FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field

from glr_main_server.state_machine import OrderError, OrderManager
from glr_main_server.state import StatusStore


def create_app(store: StatusStore, publish_estop: Callable[[bool], None],
               push_interval_s: float = 0.5,
               limo_cmd: Callable[[str], None] | None = None,
               orders: OrderManager | None = None,
               mock_runner: Any = None) -> FastAPI:
    """limo_cmd(action): 'depart' | 'return' | 'stop' 을 LIMO 도메인으로 보낸다.
    orders: 주문 상태 머신. mock_runner: mock 모드의 가짜 스킬 실행기 (단계별 실패 주입)."""
    app = FastAPI(title='glr main_server')

    @app.get('/perception/latest')
    def perception_latest() -> dict:
        # 카메라 서버 토픽 캐시에서 반환 (영상 처리는 카메라 서버에서만). stale 이면 제어가 쓰지 않는 값이다.
        c = store.perception
        return {'max_age_s': c.max_age_s, 'detections_fps': round(c.fps('detections'), 1),
                'streams': {n: c.get(n) for n in ('detections', 'box_pose', 'lid_state', 'card_order')}}

    @app.get('/status')
    def status() -> dict:
        return store.snapshot()

    @app.post('/emergency_stop')
    def emergency_stop() -> dict:
        # 어떤 상태에서도 최우선. 두 도메인에 래치 발행 → 두 로봇을 동시에 멈춘다.
        store.set_estop(True)
        publish_estop(True)
        return {'estop': True}

    @app.post('/reset')
    def reset() -> dict:
        result = store.reset()
        publish_estop(result['estop'])
        return result

    def _require_commandable() -> None:
        """비상 정지 중이거나 명령이 잠겨 있으면 로봇 명령을 거부한다 (비상 정지 API 는 예외)."""
        s = store.snapshot()
        if s['estop']:
            raise HTTPException(423, '비상 정지 중. /reset 후 다시 시도')
        if s['commands_locked']:
            raise HTTPException(423, f"명령 잠금: {s['lock_reason']}")

    @app.post('/limo/goto/{station}')
    def limo_goto(station: str) -> dict:
        _require_commandable()
        action = store.limo_stations.get(station)
        if action is None:
            raise HTTPException(404, f'알 수 없는 스테이션: {station}')
        state = store.limo_state()
        if state is None:
            raise HTTPException(503, 'LIMO 연결 안 됨 (/limo_state 없음)')
        if action == 'depart':
            # 인터록: FR5 가 작업 영역에서 빠졌다고 보고하기 전에는 LIMO 가 출발하지 않는다.
            if not store.fr5_clear:
                raise HTTPException(409, '인터록: FR5 가 아직 작업 영역에 있음')
            if state != 'IDLE':
                raise HTTPException(409, f'출발은 IDLE 에서만 가능 (현재 {state})')
        elif state != 'DOCKED':
            raise HTTPException(409, f'복귀는 DOCKED 에서만 가능 (현재 {state})')
        if limo_cmd is not None:
            limo_cmd(action)
        return {'station': station, 'action': action, 'limo_state': state}

    @app.post('/limo/stop')
    def limo_stop() -> dict:
        # 일반 정지. 비상 정지와 달리 LIMO 상태 머신을 IDLE 로 돌릴 뿐이다.
        _require_commandable()
        if limo_cmd is not None:
            limo_cmd('stop')
        return {'stopped': True}

    @app.post('/interlock/fr5_clear')
    def set_fr5_clear(value: bool = Body(..., embed=True)) -> dict:
        # 6단계 상태 머신이 FR5 보고를 받아 직접 갱신하기 전까지, 수동·시험용이다.
        _require_commandable()
        store.set_fr5_clear(value)
        return {'fr5_clear': value}

    # ---- 주문 (6단계 상태 머신) ----
    class OrderIn(BaseModel):
        fruits: list[str] | None = Field(None, description='카드 순서대로 과일 이름 (예: ["orange", "blueberry"]). '
                                                          'source=card 이고 비우면 최신 카드 인식 결과를 쓴다')
        source: str = Field('manual', description='card(카드 인식 결과) 또는 manual(수동 입력)')

    class ReorderIn(BaseModel):
        fruits: list[str] = Field(description='바꿀 전체 순서')
        base: list[str] = Field(description='요청자가 보고 있던 순서 (그 사이 바뀌었는지 확인)')

    class ExternalIn(BaseModel):
        fruits: list[str] = Field(description='로봇 프로그램이 꽂을 순서')

    class NextIn(BaseModel):
        taken: int = Field(description='지금까지 가져간 과일 수')

    class CloseIn(BaseModel):
        ok: bool
        reason: str = ''

    def _orders() -> OrderManager:
        if orders is None:
            raise HTTPException(501, '주문 상태 머신이 설정되지 않음')
        return orders

    def _call(fn: Callable, *args: Any) -> Any:
        try:
            return fn(*args)
        except OrderError as e:
            raise HTTPException(e.code, e.message)

    @app.post('/orders')
    def create_order(body: OrderIn) -> dict:
        fruits, meta = body.fruits, None
        if not fruits:
            if body.source != 'card':
                raise HTTPException(422, 'fruits 가 필요함 (source=card 이면 비워도 됨)')
            card = store.perception.get('card_order')       # 카드 인식 결과로 주문 생성
            if card['data'] is None:
                raise HTTPException(409, '카드 인식 결과가 아직 없음')
            if card['stale']:
                raise HTTPException(409, f"카드 인식 결과가 오래됨 ({card['age_s']}초 전)")
            fruits = card['data']['fruits']
            meta = {'card_confidence': card['data']['confidence'], 'card_age_s': card['age_s']}
        return _call(_orders().create, fruits, body.source, meta).view()

    @app.post('/orders/external')
    def create_external_order(body: ExternalIn) -> dict:
        return _call(_orders().create_external, body.fruits).view()

    @app.post('/orders/{order_id}/next')
    def next_fruit(order_id: str, body: NextIn) -> dict:
        return {'fruit': _call(_orders().claim_next, order_id, body.taken)}

    @app.post('/orders/{order_id}/close')
    def close_order(order_id: str, body: CloseIn) -> dict:
        return _call(_orders().close_external, order_id, body.ok, body.reason).view()

    @app.get('/orders')
    def list_orders() -> list:
        return _orders().list()

    @app.get('/orders/{order_id}')
    def get_order(order_id: str) -> dict:
        return _call(_orders().get, order_id).view()

    @app.get('/orders/{order_id}/log')
    def get_order_log(order_id: str) -> list:
        _call(_orders().get, order_id)
        return _orders().logs.read(order_id)

    @app.post('/orders/{order_id}/start')
    def start_order(order_id: str) -> dict:
        _require_commandable()
        return _call(_orders().start, order_id).view()

    @app.post('/orders/{order_id}/pause')
    def pause_order(order_id: str) -> dict:
        return _call(_orders().pause, order_id).view()      # 정지 방향 동작이라 잠금·비상 정지 중에도 허용

    @app.post('/orders/{order_id}/resume')
    def resume_order(order_id: str) -> dict:
        _require_commandable()
        return _call(_orders().resume, order_id).view()

    @app.post('/orders/{order_id}/reorder')
    def reorder_order(order_id: str, body: ReorderIn) -> dict:
        _require_commandable()
        return _call(_orders().reorder, order_id, body.fruits, body.base).view()

    @app.post('/orders/{order_id}/abort')
    def abort_order(order_id: str) -> dict:
        return _call(_orders().abort, order_id).view()

    @app.websocket('/ws/status')
    async def ws_status(ws: WebSocket) -> None:
        await ws.accept()
        try:
            while True:
                await ws.send_json(store.snapshot())
                await asyncio.sleep(push_interval_s)
        except (WebSocketDisconnect, RuntimeError):
            return

    if store.mock and mock_runner is not None:
        @app.post('/mock/fail_next/{skill}')
        def mock_fail_next(skill: str, count: int = 1, reason: str = 'injected') -> dict:
            # 단계별 실패 주입: 이 스킬이 앞으로 count 번 실패하게 한다. mock 모드에서만 존재한다.
            mock_runner.inject_failure(skill, count, reason)
            return {'skill': skill, 'count': count, 'reason': reason}

    if store.mock:
        # 서버 다운 시뮬레이션. mock 모드에서만 존재한다.
        @app.post('/mock/server_down/{name}')
        def mock_down(name: str) -> dict:
            if not store.sim_fail(name, True):
                raise HTTPException(404, f'알 수 없는 서버: {name}')
            return {'server': name, 'simulated_down': True}

        @app.post('/mock/server_up/{name}')
        def mock_up(name: str) -> dict:
            if not store.sim_fail(name, False):
                raise HTTPException(404, f'알 수 없는 서버: {name}')
            return {'server': name, 'simulated_down': False}

    return app
