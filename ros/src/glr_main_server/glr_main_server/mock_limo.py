"""가짜 LIMO (mock 모드 전용). 실제 LIMO 상태 머신과 같은 토픽 인터페이스를 흉내 낸다.

IDLE --handover_event--> DRIVING --drive_s초--> DOCKED --suction DONE--> REVERSING --drive_s초--> IDLE
/start_drive false 와 /emergency_stop 은 주행·후진을 IDLE 로 돌린다.
mock LIMO 도메인(기본 10)에서만 실행한다. 사용: ROS_DOMAIN_ID=10 ros2 run glr_main_server mock_limo_node
"""
import math
import os

import rclpy
from limo_msgs.msg import HandoverEvent, LimoStatus, StationMarker, SuctionStatus
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
from std_msgs.msg import Bool, String

from glr_main_server.config import load_config

BEST_EFFORT = QoSProfile(depth=1, reliability=ReliabilityPolicy.BEST_EFFORT)
LATCHED = QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE,
                     durability=DurabilityPolicy.TRANSIENT_LOCAL)


class MockLimo(Node):
    def __init__(self) -> None:
        super().__init__('mock_limo')
        self.declare_parameter('drive_s', 2.0)
        self.declare_parameter('stop_x_mm', 4.0)     # 도착 시 좌우 오차 (시험용)
        self.declare_parameter('marker_id', 4)
        self._drive_s = float(self.get_parameter('drive_s').value)
        self._x = float(self.get_parameter('stop_x_mm').value) / 1000.0
        self._marker = int(self.get_parameter('marker_id').value)
        self._state = 'IDLE'
        self._since = self.get_clock().now()
        self._estop = False
        self._last_pub = ''
        self._ticks = 0
        t = load_config()['topics']
        self._pub_state = self.create_publisher(String, t['limo_state'], 10)
        self._pub_station = self.create_publisher(StationMarker, t['station'], BEST_EFFORT)
        self._pub_status = self.create_publisher(LimoStatus, t['limo_status'], BEST_EFFORT)
        self.create_subscription(HandoverEvent, t['handover_event'], self._on_handover, 10)
        self.create_subscription(SuctionStatus, t['suction_status'], self._on_suction, BEST_EFFORT)
        self.create_subscription(Bool, t['start_drive'], self._on_start_drive, 10)
        self.create_subscription(Bool, t['emergency_stop'], self._on_estop, LATCHED)
        self.create_timer(0.05, self._tick)
        self.get_logger().info(f'mock_limo 시작 (domain={os.environ.get("ROS_DOMAIN_ID", "0")})')

    def _set(self, state: str) -> None:
        self._state, self._since = state, self.get_clock().now()
        self.get_logger().info(f'state={state}')

    def _on_handover(self, m: HandoverEvent) -> None:
        if m.event == HandoverEvent.HANDED_OVER and self._state == 'IDLE' and not self._estop:
            self._set('DRIVING')

    def _on_suction(self, m: SuctionStatus) -> None:
        if m.status == SuctionStatus.DONE and self._state == 'DOCKED' and not self._estop:
            self._set('REVERSING')

    def _on_start_drive(self, m: Bool) -> None:
        if not m.data and self._state != 'IDLE':
            self._set('IDLE')

    def _on_estop(self, m: Bool) -> None:
        self._estop = m.data
        if m.data and self._state in ('DRIVING', 'REVERSING'):
            self._set('IDLE')

    def _tick(self) -> None:
        elapsed = (self.get_clock().now() - self._since).nanoseconds / 1e9
        if self._state == 'DRIVING' and elapsed >= self._drive_s:
            self._set('DOCKED')
        elif self._state == 'REVERSING' and elapsed >= self._drive_s:
            self._set('IDLE')
        self._ticks += 1
        if self._state != self._last_pub or self._ticks % 10 == 0:   # 0.5초 주기
            self._pub_state.publish(String(data=self._state))
            self._last_pub = self._state
        if self._ticks % 4 == 0:                                      # 5Hz
            st = StationMarker(found=self._state in ('DRIVING', 'DOCKED'),
                               marker_id=self._marker, x=self._x, y=0.07,
                               yaw=math.pi + 0.02, size_ratio=0.4)   # 실물처럼 정면이 180°
            st.stamp = self.get_clock().now().to_msg()
            self._pub_station.publish(st)
            ls = LimoStatus(battery_voltage=11.8)
            ls.header.stamp = st.stamp
            self._pub_status.publish(ls)


def main() -> None:
    rclpy.init()
    node = MockLimo()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
