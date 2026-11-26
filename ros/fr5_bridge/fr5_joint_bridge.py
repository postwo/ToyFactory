"""FR5 실물 관절값과 그리퍼 위치를 ROS 2 로 발행한다 (읽기 전용, 로봇을 움직이지 않는다).

로봇은 접속을 하나만 받으므로 두 값을 한 프로세스에서 읽는다.
Unity 는 ROS-TCP-Endpoint 를 거쳐 받아 FR5 모델을 따라 움직인다
(Fr5JointStateSubscriber.cs, Fr5GripperSubscriber.cs).

  토픽·주기: bridge.yaml (FR5_BRIDGE_CONFIG 로 다른 파일 지정 가능)
  FR5_IP        로봇 컨트롤러 주소 (필수)
  FR5_SDK_DIR   `fairino` 패키지가 든 폴더. 이미 import 되면 비워 둬도 된다

실행:
  set -a; source .env; set +a
  python3 fr5_joint_bridge.py
"""
import os
import sys

import rclpy
from rclpy.node import Node
from sensor_msgs.msg import JointState
from std_msgs.msg import Float32

import settings
from channel import Channel
from readers import GripperReader, JointReader

# fr5.urdf 의 관절 이름. Unity 구독 스크립트가 이 이름으로 관절을 찾는다.
JOINT_NAMES = ["j1", "j2", "j3", "j4", "j5", "j6"]


def _load_sdk():
    sdk_dir = os.environ.get("FR5_SDK_DIR")
    if sdk_dir:
        sys.path.insert(0, os.path.expanduser(sdk_dir))
    try:
        from fairino import Robot
    except ImportError as e:
        raise SystemExit(
            "fairino SDK 를 찾지 못했습니다. FR5_SDK_DIR 에 `fairino` 폴더가 든 경로를 지정하세요."
        ) from e
    return Robot


class Fr5Bridge(Node):
    def __init__(self, robot, config):
        super().__init__("fr5_joint_bridge")
        self.failed = False
        self._add("관절", JointReader(robot), config["joints"], JointState, self._joint_message)
        self._add("그리퍼", GripperReader(robot), config["gripper"], Float32,
                  lambda percent: Float32(data=percent))

    def _add(self, name, reader, config, message_type, to_message):
        publisher = self.create_publisher(message_type, config.topic, 10)
        channel = Channel(name, reader, lambda value: publisher.publish(to_message(value)),
                          self.get_logger(), config.max_failures)
        self.create_timer(1.0 / config.rate_hz, lambda: self._tick(channel))
        self.get_logger().info(f"{config.topic} 발행 시작 ({config.rate_hz:.1f} Hz)")

    def _tick(self, channel):
        channel.tick()
        if channel.dead and not self.failed:
            self.failed = True
            self.get_logger().error("읽기가 계속 실패해 종료합니다")

    def _joint_message(self, radians):
        msg = JointState()
        msg.header.stamp = self.get_clock().now().to_msg()
        msg.name = JOINT_NAMES
        msg.position = radians
        return msg


def main():
    ip = os.environ.get("FR5_IP")
    if not ip:
        raise SystemExit("환경 변수 FR5_IP 가 비어 있습니다. .env.example 을 참고하세요.")
    here = os.path.dirname(os.path.abspath(__file__))
    config = settings.load(os.environ.get("FR5_BRIDGE_CONFIG") or os.path.join(here, "bridge.yaml"))
    Robot = _load_sdk()

    rclpy.init()
    robot = Robot.RPC(ip)
    node = None
    try:
        node = Fr5Bridge(robot, config)
        while rclpy.ok() and not node.failed:
            rclpy.spin_once(node, timeout_sec=0.5)
    except KeyboardInterrupt:
        pass
    finally:
        failed = node is not None and node.failed
        if node is not None:
            node.destroy_node()
        robot.CloseRPC()
        if rclpy.ok():
            rclpy.shutdown()
    if failed:
        # 서비스(Restart=always)가 다시 띄워 로봇에 새로 접속한다.
        raise SystemExit(1)


if __name__ == "__main__":
    main()
