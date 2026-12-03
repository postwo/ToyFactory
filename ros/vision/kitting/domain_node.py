"""std_msgs/String(JSON) 토픽을 한 도메인에서 주고받는 작은 ROS 노드. 키팅 쪽 도구들이 같이 쓴다.

run_kitting 은 칸 찾기·카드 읽기에서 같은 프로세스의 기본 컨텍스트로 rclpy.init()/shutdown() 을 여러 번 부른다.
그래서 여기서는 기본 컨텍스트를 쓰지 않고 노드마다 전용 컨텍스트를 연다 (키팅 첫 전체 실행에서 실제로 죽었다, 2026-11-30).
state_event.py(대시보드 사건), kitting_topics.py(Unity 용 키팅 사건), skewer_link.py(중앙서버와 꼬치 중계)가 이 위에 있다.
"""
from __future__ import annotations

import time
from typing import Callable, Optional


class Topic:
    """문자열 하나를 발행하는 발행자."""

    def __init__(self, publisher, message_type) -> None:
        self._publisher, self._type = publisher, message_type

    def publish(self, text: str) -> None:
        self._publisher.publish(self._type(data=text))

    def subscribers(self) -> int:
        return self._publisher.get_subscription_count()


class DomainNode:
    def __init__(self, name: str, domain_id: Optional[int] = None) -> None:
        import rclpy
        from rclpy.context import Context
        from rclpy.executors import SingleThreadedExecutor
        from std_msgs.msg import String
        self._String = String
        self._context = Context()
        rclpy.init(context=self._context, **({} if domain_id is None else {"domain_id": domain_id}))
        self._node = rclpy.create_node(name, context=self._context)
        self._executor = SingleThreadedExecutor(context=self._context)
        self._executor.add_node(self._node)

    def publisher(self, topic: str, qos=10) -> Topic:
        return Topic(self._node.create_publisher(self._String, topic, qos), self._String)

    def subscribe(self, topic: str, on_text: Callable[[str], None], qos=10) -> None:
        self._node.create_subscription(self._String, topic, lambda msg: on_text(msg.data), qos)

    def spin_once(self, timeout_s: float = 0.0) -> None:
        self._executor.spin_once(timeout_sec=timeout_s)

    def spin(self, seconds: float) -> None:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.spin_once(0.05)

    def wait_for_subscribers(self, topic: Topic, timeout_s: float) -> bool:
        """받는 쪽이 보일 때까지 기다린다 (보이기 전에 보낸 메시지는 잃을 수 있다)."""
        end = time.monotonic() + timeout_s
        while topic.subscribers() == 0 and time.monotonic() < end:
            self.spin(0.1)
        return topic.subscribers() > 0

    def close(self, flush_s: float = 0.3) -> None:
        """마지막 메시지가 나갈 시간을 준 뒤 닫는다. 닫다가 나는 오류는 무시한다."""
        try:
            self.spin(flush_s)
            self._node.destroy_node()
            self._context.try_shutdown()
        except Exception:      # noqa: BLE001
            pass
