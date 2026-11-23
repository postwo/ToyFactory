"""FR5 실물 관절값을 ROS 2 JointState 로 발행한다 (읽기 전용, 로봇을 움직이지 않는다).

Fairino Python SDK 로 GetActualJointPosDegree 를 주기적으로 읽어 라디안으로 바꿔 보낸다.
Unity 는 ROS-TCP-Endpoint 를 거쳐 이 토픽을 받아 FR5 모델을 따라 움직인다
(Assets/ToyFactory/Scripts/Fr5JointStateSubscriber.cs).

CONVENTIONS.md 5.2절에 따라 IP 와 SDK 경로는 소스에 쓰지 않고 환경 변수로 받는다.

  FR5_IP        로봇 컨트롤러 주소 (필수)
  FR5_SDK_DIR   `fairino` 패키지가 든 폴더. 이미 import 되면 비워 둬도 된다

ROS 파라미터:
  topic    발행 토픽 (기본 /fr5/joint_states)
  rate_hz  발행 주기 (기본 20)

실행:
  set -a; source .env; set +a
  python3 fr5_joint_bridge.py --ros-args -p rate_hz:=30.0
"""
import math
import os
import sys

import rclpy
from rclpy.node import Node
from sensor_msgs.msg import JointState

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


class Fr5JointBridge(Node):
    def __init__(self, robot):
        super().__init__("fr5_joint_bridge")
        self._robot = robot
        topic = self.declare_parameter("topic", "/fr5/joint_states").value
        rate_hz = float(self.declare_parameter("rate_hz", 20.0).value)
        if rate_hz <= 0:
            raise ValueError(f"rate_hz 는 0보다 커야 합니다: {rate_hz}")
        self._pub = self.create_publisher(JointState, topic, 10)
        self._fail_count = 0
        self.create_timer(1.0 / rate_hz, self._tick)
        self.get_logger().info(f"{topic} 발행 시작 ({rate_hz:.1f} Hz)")

    def _tick(self):
        result = self._robot.GetActualJointPosDegree()
        if not isinstance(result, (tuple, list)) or len(result) < 2 or result[0] != 0:
            self._fail_count += 1
            if self._fail_count == 1 or self._fail_count % 100 == 0:
                self.get_logger().warn(f"GetActualJointPosDegree 실패 ({self._fail_count}회): {result!r}")
            return
        degrees = [float(v) for v in result[1]]
        if len(degrees) != len(JOINT_NAMES) or not all(math.isfinite(v) for v in degrees):
            self.get_logger().warn(f"관절값 형식 오류: {degrees!r}")
            return
        if self._fail_count:
            self.get_logger().info(f"관절값 읽기 복구 (실패 {self._fail_count}회 뒤)")
            self._fail_count = 0

        msg = JointState()
        msg.header.stamp = self.get_clock().now().to_msg()
        msg.name = JOINT_NAMES
        msg.position = [math.radians(v) for v in degrees]
        self._pub.publish(msg)


def main():
    ip = os.environ.get("FR5_IP")
    if not ip:
        raise SystemExit("환경 변수 FR5_IP 가 비어 있습니다. .env.example 을 참고하세요.")
    Robot = _load_sdk()

    rclpy.init()
    robot = Robot.RPC(ip)
    node = None
    try:
        node = Fr5JointBridge(robot)
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        if node is not None:
            node.destroy_node()
        robot.CloseRPC()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == "__main__":
    main()
