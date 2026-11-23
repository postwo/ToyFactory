"""한 프로세스에서 두 ROS 도메인(LIMO, 제어)을 동시에 다루는 브리지.

도메인마다 rclpy Context, 노드, executor 를 하나씩 두고 각각 별도 스레드에서 spin 한다.
콜백은 ROS executor 스레드에서 호출되므로, FastAPI(asyncio) 쪽에서는
`RosBridge.subscribe(..., cb)` 의 cb 안에서 lock 이나
`asyncio.run_coroutine_threadsafe` 로 데이터를 넘겨야 한다.
"""
import threading
from typing import Any, Callable

import rclpy
from rclpy.context import Context
from rclpy.executors import SingleThreadedExecutor
from rclpy.node import Node


class DomainRunner:
    """도메인 하나: Context + Node + Executor + spin 스레드."""

    def __init__(self, label: str, domain_id: int, node_name: str) -> None:
        self.label = label
        self.domain_id = domain_id
        self.context = Context()
        rclpy.init(context=self.context, domain_id=domain_id)
        self.node: Node = rclpy.create_node(node_name, context=self.context)
        self._executor = SingleThreadedExecutor(context=self.context)
        self._executor.add_node(self.node)
        self._thread = threading.Thread(
            target=self._spin, name=f'ros-spin-{label}-{domain_id}', daemon=True)
        self._publishers: dict[str, Any] = {}
        self._lock = threading.Lock()

    def _spin(self) -> None:
        try:
            self._executor.spin()
        except Exception:  # 종료 중 shutdown 예외는 무시
            if self.context.ok():
                raise

    def start(self) -> None:
        self._thread.start()

    def publish(self, msg_type: type, topic: str, msg: Any, qos: Any = 10) -> None:
        with self._lock:
            pub = self._publishers.get(topic)
            if pub is None:
                pub = self.node.create_publisher(msg_type, topic, qos)
                self._publishers[topic] = pub
        pub.publish(msg)

    def subscribe(self, msg_type: type, topic: str, cb: Callable, qos: Any = 10):
        return self.node.create_subscription(msg_type, topic, cb, qos)

    def create_timer(self, period_s: float, cb: Callable):
        return self.node.create_timer(period_s, cb)

    def shutdown(self) -> None:
        self._executor.shutdown()
        self.node.destroy_node()
        self.context.try_shutdown()
        if self._thread.is_alive():
            self._thread.join(timeout=2.0)


class RosBridge:
    """domain 'limo' 와 'control' 두 개를 묶어 관리한다."""

    def __init__(self, limo_domain: int, control_domain: int,
                 node_name: str = 'main_server') -> None:
        self.limo = DomainRunner('limo', limo_domain, f'{node_name}_limo')
        self.control = DomainRunner('control', control_domain, f'{node_name}_control')

    def start(self) -> None:
        self.limo.start()
        self.control.start()

    def shutdown(self) -> None:
        self.limo.shutdown()
        self.control.shutdown()
