"""작업박스 스캔을 서비스로 부르고, 결과가 토픽으로 나올 때까지 기다린다 (run_kitting.py 가 쓴다).

스캔·발행은 publish_workbox.py 노드가 한다 (launch/kitting_perception.launch.py 가 띄운다). 이 파일은 요청하는 쪽이다:
  1. /perception/scan_workspace (std_srvs/Trigger) 를 부른다. 서비스는 요청을 받았다고만 답하고 찍는 일은 노드가 이어서 한다.
  2. /perception/workbox_items 에서 "요청한 뒤 찍은" 결과(stamp 가 요청 시각 이후)가 올 때까지 기다린다.
     (이 토픽은 마지막 값을 붙들어 두므로, 요청 전에 발행된 옛 값은 stamp 로 걸러낸다.)
기다리는 이유: 팔이 scan_workbox_r 에 있는 동안 찍어야 위치가 맞다. 발행이 끝나기 전에 팔이 움직이면 안 된다.

팔은 scan_workbox_r 에 있어야 한다 (이 파일은 팔을 움직이지 않는다).
"""
from __future__ import annotations

import json
import time
from typing import Callable, Optional

SERVICE = "/perception/scan_workspace"
TOPIC = "/perception/workbox_items"
STAMP_MARGIN_S = 0.5        # 시계 오차: 요청 시각보다 이만큼 이른 stamp 까지 새 결과로 본다


class ScanError(RuntimeError):
    """스캔 요청이 안 갔거나 결과가 안 왔다. 메시지가 이유."""


def request_scan(timeout_s: float = 30.0, service_wait_s: float = 5.0,
                 clock: Callable[[], float] = time.time) -> dict:
    """스캔을 요청하고 새 결과(JSON → dict)를 돌려준다. 안 되면 ScanError.

    run_kitting 은 같은 프로세스의 ROS 기본 컨텍스트로 rclpy.init()/shutdown() 을 여러 번 부르므로 전용 컨텍스트를 쓴다."""
    import rclpy
    from rclpy.context import Context
    from rclpy.executors import SingleThreadedExecutor
    from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
    from std_msgs.msg import String
    from std_srvs.srv import Trigger

    ctx = Context()
    rclpy.init(context=ctx)
    node = rclpy.create_node("workbox_scan_client", context=ctx)
    ex = SingleThreadedExecutor(context=ctx)       # rclpy.spin_once(node) 는 기본 컨텍스트의 전역 실행기를 쓴다 → 전용 실행기
    ex.add_node(node)
    try:
        got: dict = {}
        qos = QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.TRANSIENT_LOCAL)
        node.create_subscription(String, TOPIC, lambda m: got.__setitem__("msg", m.data), qos)
        cli = node.create_client(Trigger, SERVICE)
        if not cli.wait_for_service(timeout_sec=service_wait_s):
            raise ScanError(f"{SERVICE} 서비스가 없습니다. publish_workbox 노드가 떠 있는지 확인하세요 "
                            "(ros2 launch glr_bringup kitting_perception.launch.py).")
        t_req = clock()
        fut = cli.call_async(Trigger.Request())
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            ex.spin_once(timeout_sec=0.1)
            if fut.done() and not fut.result().success:
                raise ScanError(f"스캔 요청이 거절됐습니다: {fut.result().message}")
            if not fut.done() or "msg" not in got:     # 결과가 응답보다 먼저 와도 버리지 않고 응답을 기다린다
                continue
            raw = got.pop("msg")
            try:
                data = json.loads(raw)
            except ValueError:
                continue
            if float(data.get("stamp", 0.0)) >= t_req - STAMP_MARGIN_S:
                return data
        why = ("서비스 응답이 없습니다" if not fut.done() else
               "요청은 갔지만 새 결과가 안 옵니다 (골판지가 안 보이거나 카메라 영상이 없을 수 있습니다. publish_workbox 노드 출력을 보세요)")
        raise ScanError(f"{timeout_s:.0f} 초 안에 작업박스 스캔 결과가 오지 않았습니다: {why}")
    finally:
        ex.shutdown()
        node.destroy_node()
        rclpy.shutdown(context=ctx)


def summary(data: Optional[dict]) -> str:
    if not data:
        return "(없음)"
    return f"재료 {data.get('count', 0)}개: " + ", ".join(
        f"{i.get('fruit') or '?'}({i.get('x')}, {i.get('y')})" for i in data.get("items", []))
