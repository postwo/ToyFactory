"""카메라 서버 골격 (1단계): /health/camera_server 1Hz heartbeat 만 발행한다.

9단계에서 D435 수신·YOLO·카드 인식을 붙인다. 영상 처리는 이 서버에서만 한다.
"""
import uuid

import rclpy
from rclpy.node import Node

from glr_interfaces.msg import Health


class CameraServerNode(Node):
    def __init__(self) -> None:
        super().__init__('camera_server')
        self.declare_parameter('mock', False)
        self._mock = bool(self.get_parameter('mock').value)
        self._instance_id = uuid.uuid4().hex[:8]
        self._pub = self.create_publisher(Health, '/health/camera_server', 10)
        self.create_timer(1.0, self._beat)
        self.get_logger().info(f'camera_server 시작 (mock={self._mock}, id={self._instance_id})')

    def _beat(self) -> None:
        msg = Health()
        msg.stamp = self.get_clock().now().to_msg()
        msg.node_name = 'camera_server'
        msg.instance_id = self._instance_id
        msg.status = Health.STATUS_OK
        msg.mock = self._mock
        msg.detail = 'skeleton'
        self._pub.publish(msg)


def main() -> None:
    rclpy.init()
    node = CameraServerNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
