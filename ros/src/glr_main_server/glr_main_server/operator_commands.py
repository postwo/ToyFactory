"""대시보드의 /operator_command (std_msgs/String) 를 주문 상태 머신의 동작으로 바꾼다. ROS 와 무관.

명령: START · PAUSE · RESUME · ACK_PACK_CHECK · ACK_MATCH · ACK_COLLECTED
이 서버가 할 수 있는 상태가 아니면 아무것도 하지 않고 이유만 돌려준다. 키팅처럼 다른 프로그램이 같은
명령을 받고 있을 수 있어, 맡은 일이 없는 것은 오류가 아니다.
"""
import logging

from glr_main_server.state_machine import CREATED, PAUSED, RUNNING, OrderError, OrderManager

log = logging.getLogger('main_server.commands')

COMMANDS = ('START', 'PAUSE', 'RESUME', 'ACK_PACK_CHECK', 'ACK_MATCH', 'ACK_COLLECTED')


def _find(manager: OrderManager, state: str) -> dict | None:
    """그 상태의 가장 최근 주문."""
    matches = [order for order in manager.list() if order['state'] == state]
    return matches[-1] if matches else None


def _apply(command: str, manager: OrderManager) -> str:
    if command == 'START':
        order = _find(manager, CREATED)
        if order is None:
            return '시작할 주문이 없음'
        manager.start(order['id'])
        return f"주문 {order['id']} 시작"
    if command == 'PAUSE':
        order = _find(manager, RUNNING)
        if order is None:
            return '진행 중인 주문이 없음'
        manager.pause(order['id'], '작업자 정지')
        return f"주문 {order['id']} 일시정지 (지금 단계를 마치고 멈춤)"
    if command in ('RESUME', 'ACK_MATCH'):
        order = _find(manager, PAUSED)
        if order is None:
            return '일시정지한 주문이 없음'
        # '물품 확인했음' 은 물품을 못 찾아 멈춘 경우에만 다시 인식을 시작한다.
        if command == 'ACK_MATCH' and not str(order['step']).endswith(':scan'):
            return f"물품 인식 단계가 아님 (지금 {order['step']})"
        manager.resume(order['id'])
        return f"주문 {order['id']} 재개 ({order['step']} 부터)"
    if command == 'ACK_PACK_CHECK':
        return '패킹은 이 서버가 하지 않음: 패킹 도구를 담당자가 다시 실행'
    return '서버에서 할 일 없음 (대시보드가 대기로 돌아감)'


def handle(command: str, manager: OrderManager) -> str:
    """명령 하나를 처리하고 결과를 사람이 읽는 말로 돌려준다. 예외를 밖으로 던지지 않는다."""
    command = command.strip()
    if command not in COMMANDS:
        result = '모르는 명령'
    else:
        try:
            result = _apply(command, manager)
        except OrderError as e:
            result = f'거절: {e.message}'
    log.info('작업자 명령 %s: %s', command, result)
    return result
