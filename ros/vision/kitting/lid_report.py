"""덮개를 집고 옮기는 진행을 /packing/report (std_msgs/String, JSON) 로 보낸다. 로봇은 움직이지 않는다.

packing_tool 은 하강·검사만 보내므로, 그 앞의 집기·이동은 여기서 보낸다.

  source /opt/ros/humble/setup.bash
  python3 kitting/lid_report.py MOVING_TO_LID
  python3 kitting/lid_report.py LID_GRIPPED      # 그리퍼 출력에 "물체 잡음" 이 보일 때
  python3 kitting/lid_report.py MOVING_TO_BOX
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from typing import Callable, Optional

# 토픽과 QoS 는 manipulator/tools/packing_ros.cpp 와 같아야 한다.
TOPIC = "/packing/report"
PHASES = {                      # state → phase
    "MOVING_TO_LID": "PICK",
    "LID_GRIPPED": "PICK",
    "MOVING_TO_BOX": "CARRY",
}
SUBSCRIBER_WAIT_S = 3.0         # 받는 쪽이 보일 때까지 기다리는 시간
FLUSH_S = 1.0                   # 끝내기 전에 전달할 시간


def build(state: str) -> str:
    if state not in PHASES:
        raise ValueError(f"모르는 상태입니다: {state}")
    return json.dumps({"phase": PHASES[state], "state": state})


def open_ros(domain: Optional[int]) -> tuple[Callable[[str], None], Callable[[], None]]:
    """(보내기, 닫기). domain 이 None 이면 ROS_DOMAIN_ID 를 쓴다."""
    # ROS 가 없는 PC 에서도 시험이 돌도록 여기서 import 한다.
    import rclpy
    from rclpy.context import Context
    from rclpy.qos import DurabilityPolicy, QoSProfile
    from std_msgs.msg import String

    context = Context()
    rclpy.init(context=context, domain_id=domain)
    node = rclpy.create_node("lid_report", context=context)
    qos = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL)
    publisher = node.create_publisher(String, TOPIC, qos)

    # 바로 보내면 아직 연결되지 않은 받는 쪽이 놓친다.
    end = time.monotonic() + SUBSCRIBER_WAIT_S
    while publisher.get_subscription_count() == 0 and time.monotonic() < end:
        time.sleep(0.05)
    if publisher.get_subscription_count() == 0:
        print(f"[경고] {TOPIC} 을 받는 쪽이 보이지 않습니다. 도메인과 중계 설정을 확인하세요.", file=sys.stderr)

    def send(data: str) -> None:
        publisher.publish(String(data=data))

    def close() -> None:
        time.sleep(FLUSH_S)
        node.destroy_node()
        context.try_shutdown()

    return send, close


def main(argv=None, opener=open_ros) -> int:
    ap = argparse.ArgumentParser(description="덮개 진행 상태 하나를 보낸다.")
    ap.add_argument("state", choices=tuple(PHASES))
    ap.add_argument("--domain", type=int, help="보낼 ROS 도메인 (기본: ROS_DOMAIN_ID)")
    a = ap.parse_args(argv)

    try:
        send, close = opener(a.domain)
        try:
            send(build(a.state))
        finally:
            close()
    except Exception as e:  # noqa: BLE001  ROS 가 없거나 보내지 못한 이유를 알려 준다
        print(f"[오류] {a.state} 를 보내지 못했습니다: {e}", file=sys.stderr)
        return 1
    print(f"보냄: {PHASES[a.state]} / {a.state}")
    return 0


if __name__ == "__main__":
    sys.exit(main())