"""ROS 와 로봇 없이 도는 시험: python3 -m unittest discover -s tests"""
import math
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import settings  # noqa: E402
from channel import Channel  # noqa: E402
from readers import GripperReader, JointReader, ReadError  # noqa: E402


class FakeRobot:
    def __init__(self, joints=None, gripper=None):
        self.joints = joints
        self.gripper = gripper

    def GetActualJointPosDegree(self):
        return self.joints

    def GetGripperCurPosition(self):
        return self.gripper


class FakeLog:
    def __init__(self):
        self.lines = []

    def warn(self, text):
        self.lines.append(("warn", text))

    def info(self, text):
        self.lines.append(("info", text))


class ReaderTests(unittest.TestCase):
    def test_joints_are_converted_to_radians(self):
        values = JointReader(FakeRobot(joints=(0, [180, 0, 0, 0, 0, 90]))).read()
        self.assertAlmostEqual(values[0], math.pi)
        self.assertAlmostEqual(values[5], math.pi / 2)

    def test_bad_joint_responses_are_rejected(self):
        for response in (-1, (14, [0] * 6), (0, [0] * 5), (0, [float("nan")] * 6)):
            with self.assertRaises(ReadError, msg=repr(response)):
                JointReader(FakeRobot(joints=response)).read()

    def test_gripper_accepts_both_sdk_shapes(self):
        for response in ((0, [0, 70]), (0, 0, 70)):
            self.assertEqual(GripperReader(FakeRobot(gripper=response)).read(), 70.0)

    def test_bad_gripper_responses_are_rejected(self):
        for response in (14, (14, [0, 50]), (0, [50]), (0, [0, 101]), (0, [0, None])):
            with self.assertRaises(ReadError, msg=repr(response)):
                GripperReader(FakeRobot(gripper=response)).read()


class ChannelTests(unittest.TestCase):
    def setUp(self):
        self.robot = FakeRobot(gripper=14)
        self.sent = []
        self.log = FakeLog()
        self.channel = Channel("g", GripperReader(self.robot), self.sent.append, self.log,
                               max_failures=3)

    def test_failures_log_once_then_recovery(self):
        self.channel.tick()
        self.channel.tick()
        self.robot.gripper = (0, [0, 10])
        self.channel.tick()
        self.assertEqual(self.sent, [10.0])
        self.assertEqual([level for level, _ in self.log.lines], ["warn", "info"])
        self.assertEqual(self.channel.failures, 0)

    def test_dead_after_max_consecutive_failures(self):
        self.channel.tick()
        self.channel.tick()
        self.assertFalse(self.channel.dead)
        self.channel.tick()
        self.assertTrue(self.channel.dead)
        self.assertEqual(self.sent, [])

    def test_zero_max_never_dies(self):
        channel = Channel("g", GripperReader(self.robot), self.sent.append, self.log)
        for _ in range(500):
            channel.tick()
        self.assertFalse(channel.dead)


class SettingsTests(unittest.TestCase):
    def test_shipped_yaml_loads(self):
        config = settings.load(os.path.join(os.path.dirname(HERE), "bridge.yaml"))
        self.assertEqual(config["joints"].topic, "/fr5/joint_states")
        self.assertEqual(config["gripper"].topic, "/fr5/gripper_position")

    def test_invalid_rate_is_rejected(self):
        with self.assertRaises(ValueError):
            settings.ChannelSettings("/t", 0)


if __name__ == "__main__":
    unittest.main()
