"""fr5_server 상태 소켓 받기 시험 (ROS·로봇 없이): python3 -m unittest discover -s tests"""
import pytest
import math
import os
import socket
import sys
import tempfile
import threading
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from readers import ReadError, ServerGripperReader, ServerJointReader  # noqa: E402
from server_source import ServerStateSource, default_state_socket, parse_line  # noqa: E402

GOOD = ('{"t":1764750000.123,"joints_deg":[0,-90,90,-90,-90,180],"tcp":[1,2,3,4,5,6],'
        '"gripper_pos":100,"gripper_state":1,"main_code":0,"sub_code":0,"robot_state":1}')


class FakeLog:
    def __init__(self):
        self.lines = []

    def warn(self, text):
        self.lines.append(("warn", text))

    def info(self, text):
        self.lines.append(("info", text))


class FakeServer:
    """fr5_server 의 상태 소켓 흉내: 붙은 구독자에게 줄을 보낸다."""

    def __init__(self, path):
        self.path = path
        self.listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.listener.bind(path)
        self.listener.listen(4)
        self.clients = []
        self._accepting = True
        self._thread = threading.Thread(target=self._accept, daemon=True)
        self._thread.start()

    def _accept(self):
        while self._accepting:
            try:
                conn, _ = self.listener.accept()
            except OSError:
                return
            self.clients.append(conn)

    def send(self, data):
        for c in list(self.clients):
            c.sendall(data)

    def close(self):
        self._accepting = False
        for c in self.clients:
            c.close()
        self.listener.close()
        os.unlink(self.path)


def wait_until(condition, timeout=3.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(0.01)
    return False


class ParseTests(unittest.TestCase):
    def test_good_line(self):
        sample = parse_line(GOOD)
        self.assertEqual(sample["joints_deg"], [0, -90, 90, -90, -90, 180])
        self.assertEqual(sample["gripper_pos"], 100.0)
        self.assertAlmostEqual(sample["t"], 1764750000.123)

    def test_bad_lines_are_dropped(self):
        for line in ("", "not json", "[]", '{"t":1}',
                     GOOD.replace("[0,-90,90,-90,-90,180]", "[0,1,2]"),
                     GOOD.replace("[0,-90", "[null,-90"),
                     GOOD.replace('"gripper_pos":100', '"gripper_pos":"x"')):
            self.assertIsNone(parse_line(line), line)

    def test_default_socket_follows_server_rule(self):
        old = os.environ.pop("FR5_SERVER_SOCK", None)
        try:
            self.assertEqual(default_state_socket(), f"/tmp/fr5_server_{os.getuid()}.sock.state")
            os.environ["FR5_SERVER_SOCK"] = "/tmp/x.sock"
            self.assertEqual(default_state_socket(), "/tmp/x.sock.state")
        finally:
            os.environ.pop("FR5_SERVER_SOCK", None)
            if old is not None:
                os.environ["FR5_SERVER_SOCK"] = old


class FakeSource:
    def __init__(self, sample=None, received=None):
        self.sample, self.received = sample, received

    def latest(self):
        return self.sample, self.received


class ReaderTests(unittest.TestCase):
    def test_fresh_sample_is_converted(self):
        source = FakeSource(parse_line(GOOD), 10.0)
        joints = ServerJointReader(source, clock=lambda: 10.1).read()
        self.assertAlmostEqual(joints[1], -math.pi / 2)
        self.assertAlmostEqual(joints[5], math.pi)
        self.assertEqual(ServerGripperReader(source, clock=lambda: 10.1).read(), 100.0)

    def test_missing_or_stale_is_an_error(self):
        with self.assertRaises(ReadError):
            ServerJointReader(FakeSource(), clock=lambda: 0).read()
        with self.assertRaises(ReadError):
            ServerJointReader(FakeSource(parse_line(GOOD), 10.0), clock=lambda: 10.6).read()

    def test_gripper_out_of_range_is_an_error(self):
        source = FakeSource(parse_line(GOOD.replace('"gripper_pos":100', '"gripper_pos":101')), 0.0)
        with self.assertRaises(ReadError):
            ServerGripperReader(source, clock=lambda: 0.0).read()


class SourceTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, "fr5_server.sock.state")
        self.log = FakeLog()
        self.source = ServerStateSource(self.path, retry_s=0.05, log=self.log)

    def tearDown(self):
        self.source.stop()

    def test_waits_without_server_then_connects(self):
        self.source.start()
        time.sleep(0.2)
        self.assertEqual(self.source.latest(), (None, None))
        self.assertEqual([lvl for lvl, _ in self.log.lines], ["warn"], "기다림 알림은 한 번만")
        server = FakeServer(self.path)
        try:
            self.assertTrue(wait_until(lambda: server.clients))
            server.send((GOOD + "\n").encode())
            self.assertTrue(wait_until(lambda: self.source.latest()[0] is not None))
            self.assertEqual(self.source.latest()[0]["gripper_pos"], 100.0)
        finally:
            server.close()

    def test_split_lines_and_garbage(self):
        server = FakeServer(self.path)
        try:
            self.source.start()
            self.assertTrue(wait_until(lambda: server.clients))
            line = GOOD.replace('"gripper_pos":100', '"gripper_pos":40') + "\n"
            server.send(b"garbage\n" + line[:30].encode())
            time.sleep(0.1)
            self.assertIsNone(self.source.latest()[0])
            server.send(line[30:].encode())
            self.assertTrue(wait_until(lambda: self.source.latest()[0] is not None))
            self.assertEqual(self.source.latest()[0]["gripper_pos"], 40.0)
        finally:
            server.close()

    def test_reconnects_after_server_restart(self):
        server = FakeServer(self.path)
        self.source.start()
        self.assertTrue(wait_until(lambda: self.source.connected))
        server.close()   # 서버가 끝남 (빌려주기, 재시작)
        self.assertTrue(wait_until(lambda: not self.source.connected))
        server = FakeServer(self.path)
        try:
            self.assertTrue(wait_until(lambda: self.source.connected))
            server.send((GOOD + "\n").encode())
            self.assertTrue(wait_until(lambda: self.source.latest()[0] is not None))
        finally:
            server.close()


if __name__ == "__main__":
    unittest.main()


def test_rclpy_logger_accepts_both_levels():
    """rclpy 로거는 같은 호출 줄에서 심각도가 바뀌면 예외를 낸다. 붙음(info) -> 끊김(warn) 이 모두 지나가야 한다."""
    rclpy_logging = pytest.importorskip("rclpy.logging")
    source = ServerStateSource(path="/nonexistent", log=rclpy_logging.get_logger("test_state_source"))
    source._say("info", "붙었습니다")
    source._say("warn", "끊겼습니다")
    source._say("info", "다시 붙었습니다")
