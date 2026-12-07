"""FR5 실물 관절값과 그리퍼 위치를 ROS 2 로 발행한다 (읽기 전용, 로봇을 움직이지 않는다).

로봇은 접속을 하나만 받고, 그 접속은 상주 서버(ros/manipulator 의 fr5_server)가 계속 쥔다 (2026-12-03).
그래서 기본은 서버가 흘려보내는 실시간 상태(<서버 소켓>.state)를 받아 발행한다. 이동 명령 중에도 끊기지 않는다.
서버가 꺼져 있으면 켜지 않고 기다린다 (키팅이나 `python3 ros/vision/kitting/fr5_client.py start` 가 켠다).
Unity 는 ROS-TCP-Endpoint 를 거쳐 받아 FR5 모델을 따라 움직인다
(Fr5JointStateSubscriber.cs, Fr5GripperSubscriber.cs).

  토픽·주기: bridge.yaml (FR5_BRIDGE_CONFIG 로 다른 파일 지정 가능)
  FR5_BRIDGE_SOURCE  server(기본) | sdk
    server: fr5_server 의 상태 소켓에서 읽는다. 서버와 같은 PC·같은 사용자로 실행한다.
            FR5_SERVER_SOCK 를 바꿨으면 같은 값을 준다. FR5_IP·SDK 는 필요 없다.
    sdk:    로봇에 직접 접속한다 (fr5_server 를 쓰지 않을 때만: FR5_NO_SERVER=1 로 시험할 때 등).
            FR5_IP (필수), FR5_SDK_DIR (`fairino` 패키지가 든 폴더)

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
from readers import GripperReader, JointReader, ServerGripperReader, ServerJointReader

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
    def __init__(self, joint_reader, gripper_reader, config, never_give_up=False):
        """never_give_up: 서버에서 읽을 때는 서버가 다시 켜질 수 있으므로 실패가 이어져도 끝나지 않는다."""
        super().__init__("fr5_joint_bridge")
        self.failed = False
        self._never_give_up = never_give_up
        self._add("관절", joint_reader, config["joints"], JointState, self._joint_message)
        self._add("그리퍼", gripper_reader, config["gripper"], Float32,
                  lambda percent: Float32(data=percent))

    def _add(self, name, reader, config, message_type, to_message):
        publisher = self.create_publisher(message_type, config.topic, 10)
        max_failures = 0 if self._never_give_up else config.max_failures
        channel = Channel(name, reader, lambda value: publisher.publish(to_message(value)),
                          self.get_logger(), max_failures)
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


def _source_mode():
    mode = (os.environ.get("FR5_BRIDGE_SOURCE") or "server").strip().lower()
    if mode not in ("server", "sdk"):
        raise SystemExit(f"FR5_BRIDGE_SOURCE 는 server 또는 sdk 여야 합니다: {mode!r}")
    return mode


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    config = settings.load(os.environ.get("FR5_BRIDGE_CONFIG") or os.path.join(here, "bridge.yaml"))
    if _source_mode() == "server":
        run_from_server(config)
    else:
        run_from_sdk(config)


def run_from_server(config):
    """fr5_server 의 상태 소켓에서 읽는다. 로봇에 접속하지 않고, 서버를 켜지도 않는다."""
    from server_source import ServerStateSource

    rclpy.init()
    node = None
    source = None
    try:
        source = ServerStateSource(log=rclpy.logging.get_logger("fr5_joint_bridge"))
        node = Fr5Bridge(ServerJointReader(source), ServerGripperReader(source), config, never_give_up=True)
        source.start()
        node.get_logger().info(f"fr5_server 상태 소켓에서 읽습니다: {source.path}")
        while rclpy.ok():
            rclpy.spin_once(node, timeout_sec=0.5)
    except KeyboardInterrupt:
        pass
    finally:
        if source is not None:
            source.stop()
        if node is not None:
            node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


def run_from_sdk(config):
    """로봇에 직접 접속한다. fr5_server 가 켜져 있으면 접속이 부딪힌다 (FR5 는 한 곳에서만 접속을 받는다)."""
    ip = os.environ.get("FR5_IP")
    if not ip:
        raise SystemExit("환경 변수 FR5_IP 가 비어 있습니다. .env.example 을 참고하세요.")
    Robot = _load_sdk()

    rclpy.init()
    robot = Robot.RPC(ip)
    node = None
    try:
        node = Fr5Bridge(JointReader(robot), GripperReader(robot), config)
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
