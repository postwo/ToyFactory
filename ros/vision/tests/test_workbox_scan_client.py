"""작업박스 스캔 서비스 요청 (run_kitting → publish_workbox 노드) 시험. 가짜 노드로, 다른 ROS 도메인에서. 로봇·카메라 없이."""
import json
import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "kitting"))

rclpy = pytest.importorskip("rclpy")
import workbox_scan_client as WS  # noqa: E402


class FakeScanNode:
    """publish_workbox 노드 흉내: 서비스를 받으면 delay 초 뒤 workbox_items 를 발행한다. old_stamp 가 있으면 시작할 때 옛 값을 붙들어 둔다."""

    def __init__(self, delay=0.3, reply=True, publish=True, old_stamp=None):
        from rclpy.context import Context
        from rclpy.executors import SingleThreadedExecutor
        from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
        from std_msgs.msg import String
        from std_srvs.srv import Trigger
        self.String, self.delay, self.publish = String, delay, publish
        self.ctx = Context()
        rclpy.init(context=self.ctx)
        self.node = rclpy.create_node("fake_workbox", context=self.ctx)
        self.pub = self.node.create_publisher(String, WS.TOPIC, QoSProfile(
            depth=1, reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.TRANSIENT_LOCAL))
        if old_stamp is not None:
            self.pub.publish(String(data=json.dumps({"stamp": old_stamp, "count": 9, "items": []})))

        def on_call(_req, resp):
            resp.success, resp.message = reply, "ok" if reply else "거절"
            if reply and self.publish:
                threading.Timer(self.delay, self.emit).start()
            return resp
        self.node.create_service(Trigger, WS.SERVICE, on_call)
        self.ex = SingleThreadedExecutor(context=self.ctx)
        self.ex.add_node(self.node)
        self.stop = False
        self.t = threading.Thread(target=self.spin, daemon=True)
        self.t.start()

    def emit(self):
        items = [{"id": 0, "fruit": "grape", "x": 557.3, "y": 0.8}]
        self.pub.publish(self.String(data=json.dumps({"stamp": time.time(), "count": 1, "items": items})))

    def spin(self):
        while not self.stop:
            self.ex.spin_once(timeout_sec=0.05)

    def close(self):
        self.stop = True
        self.t.join(1.0)
        self.node.destroy_node()
        rclpy.shutdown(context=self.ctx)


@pytest.fixture(autouse=True)
def other_domain(monkeypatch):
    monkeypatch.setenv("ROS_DOMAIN_ID", "97")       # 진짜 토픽과 섞이지 않게


def test_returns_fresh_result_and_ignores_older_latched_one():
    f = FakeScanNode(old_stamp=1.0)
    try:
        data = WS.request_scan(timeout_s=10)
        assert data["count"] == 1 and data["items"][0]["fruit"] == "grape"      # 옛 값(count 9, stamp 1.0)이 아니라 요청 뒤 값
        assert "포도" not in WS.summary(data) and "grape(557.3, 0.8)" in WS.summary(data)
    finally:
        f.close()


def test_no_service_raises_clear_error():
    with pytest.raises(WS.ScanError, match="publish_workbox"):
        WS.request_scan(timeout_s=2, service_wait_s=0.5)


def test_rejected_request_raises():
    f = FakeScanNode(reply=False)
    try:
        with pytest.raises(WS.ScanError, match="거절"):
            WS.request_scan(timeout_s=5)
    finally:
        f.close()


def test_no_result_times_out_with_reason():
    f = FakeScanNode(publish=False)
    try:
        with pytest.raises(WS.ScanError, match="새 결과가 안 옵니다"):
            WS.request_scan(timeout_s=1.5)
    finally:
        f.close()


def test_does_not_hold_default_rclpy_context():
    """run_kitting 은 같은 프로세스에서 기본 컨텍스트로 rclpy.init()/shutdown() 을 반복한다."""
    f = FakeScanNode()
    try:
        WS.request_scan(timeout_s=10)
        for _ in range(2):
            rclpy.init()
            rclpy.shutdown()
    finally:
        f.close()
