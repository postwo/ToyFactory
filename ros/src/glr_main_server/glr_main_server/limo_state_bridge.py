"""LIMO 상태 추정 노드: LIMO 도메인의 기존 토픽으로 상태를 추정해 /limo_state 를 0.5 초마다 내보낸다 (이 PC 에서 실행).

서버(limo_link.py)는 /limo_state 로 LIMO 상태와 살아 있음을 안다. 실제 LIMO 는 이 토픽을 내지 않으므로 LIMO 쪽 코드를 고치지 않고
이 PC 가 LIMO 가 내보내는 토픽(/state_event, /cmd_vel, /suction_status, /start_drive)에서 상태를 만들어 준다 (limo_state_estimator.py).
LIMO 의 /cmd_vel 이 끊기면 /limo_state 도 내지 않아 서버가 LIMO 를 offline 으로 본다.
실제 LIMO 도메인에서만 쓴다 (mock 에서는 mock_limo_node 가 /limo_state 를 낸다). 사용: ros2 run glr_main_server limo_state_bridge
"""
import rclpy
from geometry_msgs.msg import Twist
from limo_msgs.msg import SuctionStatus
from rclpy.node import Node
from std_msgs.msg import Bool, String

from glr_main_server.config import load_config
from glr_main_server.limo_state_estimator import LimoStateEstimator


class LimoStateBridge(Node):
    def __init__(self) -> None:
        super().__init__('limo_state_bridge')
        for name, default in (('publish_hz', 2.0), ('settle_s', 1.0), ('reverse_start_timeout_s', 5.0),
                              ('driving_stall_s', 4.0), ('alive_timeout_s', 2.0)):
            self.declare_parameter(name, default)
        cfg = load_config()
        topics = cfg['topics']
        p = lambda n: float(self.get_parameter(n).value)  # noqa: E731
        self._est = LimoStateEstimator(settle_s=p('settle_s'), reverse_start_timeout_s=p('reverse_start_timeout_s'),
                                       driving_stall_s=p('driving_stall_s'), alive_timeout_s=p('alive_timeout_s'))
        self._pub = self.create_publisher(String, topics['limo_state'], 10)
        self.create_subscription(String, topics['state_event'], lambda m: self._est.on_state_event(m.data), 10)
        self.create_subscription(Twist, topics['cmd_vel'], lambda m: self._est.on_cmd_vel(m.linear.x, m.angular.z), 10)
        self.create_subscription(SuctionStatus, topics['suction_status'], self._on_suction, 10)
        self.create_subscription(Bool, topics['start_drive'], lambda m: None if m.data else self._est.on_stop_signal(), 10)
        self.create_timer(1.0 / p('publish_hz'), self._publish)
        self._last = None
        self.get_logger().info('limo_state_bridge 시작: LIMO 토픽으로 상태를 추정해 %s 로 냅니다' % topics['limo_state'])

    def _on_suction(self, msg: SuctionStatus) -> None:
        if msg.status == SuctionStatus.DONE:
            self._est.on_suction_done()

    def _publish(self) -> None:
        state = self._est.update()
        if not self._est.alive():
            if self._last is not None:
                self.get_logger().warning('LIMO /cmd_vel 이 끊겨 /limo_state 를 내지 않습니다 (서버는 offline 으로 봄)')
            self._last = None
            return
        if state != self._last:
            self.get_logger().info(f'LIMO 상태 {self._last} -> {state}')
            self._last = state
        self._pub.publish(String(data=state))


def main() -> None:
    rclpy.init()
    node = LimoStateBridge()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
