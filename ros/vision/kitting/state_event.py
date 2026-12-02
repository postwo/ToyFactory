"""키팅 진행을 대시보드가 읽는 /state_event (std_msgs/String, JSON) 로 보낸다.

약속은 dashboard/src/features/process/domain/events.ts 와 같다: {"code": "...", "round": 1, "fruit": "..."}.
키팅 도구는 카메라·로봇 도메인(87)에서 돌고 대시보드는 서버 도메인(1)을 보므로, 알림용 ROS 컨텍스트를 따로 연다.
runlog 처럼 시작(start)하지 않았으면 아무것도 하지 않고, 알림이 실패해도 팔 작업은 계속한다.

자동으로 알 수 없는 일(패킹 합격, 적재, 전체 완료)은 확인한 사람이 한 줄로 보낸다:
  source /opt/ros/humble/setup.bash
  python3 kitting/state_event.py PACK_OK --gap-mm 3.2 --tilt-deg 1.1
  python3 kitting/state_event.py LOADED
  python3 kitting/state_event.py DONE --round 2
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from typing import Callable, Optional

TOPIC = "/state_event"
COMMAND_TOPIC = "/operator_command"
# dashboard/src/features/process/domain/events.ts 의 코드 중 로봇 쪽이 보내는 것
CODES = (
    "OPERATOR_START", "CARD_PARSED", "ITEM_PACKED", "KITTING_DONE", "PACKING", "PACK_CHECK_FAIL", "PACK_RETRY",
    "PACK_FAIL", "PACK_OK", "LOADED", "DRIVING", "ARRIVED", "LID_OPEN", "MATCH_FAIL", "MATCH_OK", "SKEWERING",
    "ITEM_SKEWERED", "ALL_SKEWERED", "DONE", "PERSON_STOP", "PERSON_CLEARED", "OPERATOR_PAUSE",
    "OPERATOR_RESUME", "ESTOP_BUTTON", "RUN_STOPPED",
)
DEFAULT_DOMAIN = 1            # 환경 변수 GLR_STATE_DOMAIN 으로 바꾼다
SUBSCRIBER_WAIT_S = 2.0       # 첫 사건이 사라지지 않게 받는 쪽(rosbridge)이 보일 때까지 기다리는 시간
FLUSH_S = 0.5                 # 끝내기 전에 마지막 사건이 나갈 시간

_publish: Optional[Callable[[str], None]] = None
_close: Optional[Callable[[], None]] = None
_receive: Optional[Callable[[float], list]] = None
_round = 1


def _open_ros() -> tuple:
    """(보내기, 닫기, 명령 받기) 를 돌려준다."""
    import rclpy
    from rclpy.context import Context
    from rclpy.executors import SingleThreadedExecutor
    from std_msgs.msg import String

    context = Context()
    rclpy.init(context=context, domain_id=int(os.environ.get("GLR_STATE_DOMAIN", DEFAULT_DOMAIN)))
    node = rclpy.create_node("run_kitting_state", context=context)
    publisher = node.create_publisher(String, TOPIC, 10)
    inbox: list[str] = []
    node.create_subscription(String, COMMAND_TOPIC, lambda m: inbox.append(m.data), 10)
    executor = SingleThreadedExecutor(context=context)
    executor.add_node(node)

    def receive(timeout_s: float) -> list[str]:
        # 움직이는 동안 쌓인 명령까지 모두 꺼낸 뒤, 새 명령을 timeout_s 만큼 기다린다.
        for _ in range(20):
            executor.spin_once(timeout_sec=0.0)
        if timeout_s > 0 and not inbox:
            executor.spin_once(timeout_sec=timeout_s)
        got = list(inbox)
        inbox.clear()
        return got
    end = time.monotonic() + SUBSCRIBER_WAIT_S
    while publisher.get_subscription_count() == 0 and time.monotonic() < end:
        time.sleep(0.05)

    def close() -> None:
        time.sleep(FLUSH_S)
        node.destroy_node()
        context.try_shutdown()

    return (lambda data: publisher.publish(String(data=data))), close, receive


def start(opener: Callable[[], tuple] = _open_ros) -> None:
    global _publish, _close, _receive, _round
    _round = 1
    try:
        _publish, _close, *rest = opener()
        _receive = rest[0] if rest else None
    except Exception as e:  # noqa: BLE001  화면 알림이 안 될 뿐 키팅은 계속한다
        _publish = _close = _receive = None
        print(f"[알림] {TOPIC} 을 열지 못해 대시보드에 진행을 보내지 않습니다: {e}", file=sys.stderr)


def receiver() -> Optional[Callable[[float], list]]:
    """작업자 명령을 받는 함수. 열지 않았거나 받을 수 없으면 None."""
    return _receive


def set_round(number: int) -> None:
    """이후 사건에 붙는 라운드(1·2). 꼬치 하나가 한 라운드다."""
    global _round
    _round = number


def emit(code: str, **values) -> None:
    if _publish is None:
        return
    body = {"code": code, "round": _round, **{k: v for k, v in values.items() if v is not None}}
    try:
        _publish(json.dumps(body, ensure_ascii=False))
    except Exception as e:  # noqa: BLE001
        print(f"[알림] {code} 를 보내지 못했습니다: {e}", file=sys.stderr)


def stop() -> None:
    global _publish, _close, _receive
    close, _publish, _close, _receive = _close, None, None, None
    if close is None:
        return
    try:
        close()
    except Exception as e:  # noqa: BLE001
        print(f"[알림] 알림 연결을 닫지 못했습니다: {e}", file=sys.stderr)


def main(argv=None, opener: Callable[[], tuple] = _open_ros) -> int:
    ap = argparse.ArgumentParser(description="대시보드에 진행 사건 하나를 보낸다. 로봇은 움직이지 않는다.")
    ap.add_argument("code", choices=CODES)
    ap.add_argument("--round", type=int, choices=(1, 2), default=1)
    ap.add_argument("--fruit")
    ap.add_argument("--gap-mm", type=float)
    ap.add_argument("--tilt-deg", type=float)
    ap.add_argument("--stop-error-m", type=float)
    ap.add_argument("--retry", type=int)
    a = ap.parse_args(argv)
    start(opener)
    if _publish is None:
        return 1
    set_round(a.round)
    emit(a.code, fruit=a.fruit, gap_mm=a.gap_mm, tilt_deg=a.tilt_deg, stop_error_m=a.stop_error_m, retry=a.retry)
    stop()
    print(f"보냄: {a.code} (라운드 {a.round})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
