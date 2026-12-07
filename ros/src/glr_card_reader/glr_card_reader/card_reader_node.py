"""키팅 카드 인식 노드 (PC1, 제어 도메인).

키팅 쪽이 FR5 를 카드 자세로 옮긴 뒤 서비스를 부르면:
  1) D435 컬러 토픽의 최신 프레임으로 카드를 인식한다 (ros/vision/cards/card_id.py, SIFT → 색 대조).
     같은 카드가 need 번 확정되면 끝. 다른 카드가 섞여 나오거나 read_timeout_s 안에 못 정하면 실패.
  2) /perception/card_order (glr_interfaces/CardOrder) 를 한 번 발행한다.
     같이 /perception/card_page (std_msgs/String, JSON {card_id, skewer, confidence, stamp}) 도 발행한다 (Unity 가 카드를 고른다).
     card_page 는 마지막 값을 붙들어 두므로(transient_local) 나중에 켠 Unity 도 마지막 카드를 받는다.
  3) create_order 가 true 면 메인 서버 POST /orders 로 주문을 만든다 (과일 순서를 직접 넣음).
     주문은 LIMO 도착(wait_arrival)을 기다렸다가 꼬치 작업을 한다 → 카드 결과가 주문에 저장된다.
  응답 message 는 JSON: card_id, skewer, fruits, other_fruits, confidence, method, order_id (키팅 쪽이 재료 목록으로 쓴다).

  ros2 service call /perception/read_card std_srvs/srv/Trigger
  ros2 param set /card_reader skewer 2      # 사이클 2 (다른 꼬치). 기본 1 = 번호 옆 꼬치

카메라 장치를 직접 열거나 카메라 설정을 바꾸지 않는다 (realsense 노드 토픽만 구독).
fruits / other_fruits 는 인덱스 0 = 막대기 쪽 재료이고 0 부터 꽂는다 (CardOrder.msg).
"""
import json
import sys
import threading
import time

import numpy as np
import rclpy
from rclpy.callback_groups import MutuallyExclusiveCallbackGroup
from rclpy.executors import MultiThreadedExecutor
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
from sensor_msgs.msg import Image
from std_msgs.msg import String
from std_srvs.srv import Trigger

from glr_interfaces.msg import CardOrder
from glr_card_reader.logic import Vote, card_page_json, confidence, create_order, find_cards_dir, order_fields

SENSOR_QOS = QoSProfile(depth=1, reliability=ReliabilityPolicy.BEST_EFFORT)
LATCHED_QOS = QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.TRANSIENT_LOCAL)


def image_to_bgr(msg: Image) -> np.ndarray:
    enc = msg.encoding.lower()
    if enc not in ('rgb8', 'bgr8'):
        raise ValueError(f'지원하지 않는 컬러 인코딩: {msg.encoding} (rgb8/bgr8 만)')
    a = np.frombuffer(msg.data, np.uint8).reshape(msg.height, msg.step)[:, :msg.width * 3]
    a = a.reshape(msg.height, msg.width, 3)
    return np.ascontiguousarray(a[..., ::-1]) if enc == 'rgb8' else a.copy()


class CardReaderNode(Node):
    def __init__(self) -> None:
        super().__init__('card_reader')
        self.declare_parameter('color_topic', '/camera/camera/color/image_raw')
        self.declare_parameter('cards_dir', '')               # 비우면 GLR_CARDS_DIR, 소스 트리 ros/vision/cards 순
        self.declare_parameter('skewer', 1)                   # 1 = 번호 옆 꼬치 (사이클 1), 2 = 다른 꼬치 (사이클 2)
        self.declare_parameter('need', 3)                     # 같은 카드가 이만큼 확정되면 결과로 씀
        self.declare_parameter('read_timeout_s', 15.0)        # 이 안에 못 정하면 실패 (한 프레임 인식 약 0.5~1초)
        self.declare_parameter('create_order', True)          # 메인 서버에 주문 생성
        self.declare_parameter('main_server_url', 'http://localhost:8000')

        cards_dir = find_cards_dir(str(self.get_parameter('cards_dir').value))
        if cards_dir is None:
            raise RuntimeError('card_id.py 를 못 찾음 (cards_dir 파라미터 또는 GLR_CARDS_DIR 로 ros/vision/cards 지정)')
        sys.path.insert(0, str(cards_dir))
        import card_id  # noqa: E402  (ros/vision/cards/card_id.py)
        self._card_id = card_id
        self._ident = card_id.CardIdentifier()
        self.get_logger().info(f'카드 기준 그림 {len(self._ident.refs)}면 읽음 ({cards_dir})')

        self._lock = threading.Lock()
        self._frame: np.ndarray | None = None
        self._frame_seq = 0
        self._busy = False
        self._pub = self.create_publisher(CardOrder, '/perception/card_order', 10)
        self._page_pub = self.create_publisher(String, '/perception/card_page', LATCHED_QOS)
        self.create_subscription(Image, str(self.get_parameter('color_topic').value), self._on_color, SENSOR_QOS,
                                 callback_group=MutuallyExclusiveCallbackGroup())
        self.create_service(Trigger, '/perception/read_card', self._on_read,
                            callback_group=MutuallyExclusiveCallbackGroup())
        self.get_logger().info('준비됨: ros2 service call /perception/read_card std_srvs/srv/Trigger')

    def _on_color(self, msg: Image) -> None:
        try:
            frame = image_to_bgr(msg)
        except ValueError as e:
            self.get_logger().error(str(e), throttle_duration_sec=5.0)
            return
        with self._lock:
            self._frame, self._frame_seq = frame, self._frame_seq + 1

    def _next_frame(self, last_seq: int, deadline: float):
        """last_seq 보다 새 프레임을 기다려 (seq, 프레임). 시간이 다 되면 (last_seq, None)."""
        while time.monotonic() < deadline:
            with self._lock:
                if self._frame is not None and self._frame_seq != last_seq:
                    return self._frame_seq, self._frame
            time.sleep(0.02)
        return last_seq, None

    def _read(self) -> tuple[bool, dict]:
        cid = self._card_id
        need = int(self.get_parameter('need').value)
        skewer = int(self.get_parameter('skewer').value)
        deadline = time.monotonic() + float(self.get_parameter('read_timeout_s').value)
        with self._lock:
            seq = self._frame_seq   # 요청 전에 받아 둔 프레임은 쓰지 않는다 (팔이 다른 자세였을 수 있음)
        vote = Vote(need)
        while not vote.done and not vote.conflict:
            seq, frame = self._next_frame(seq, deadline)
            if frame is None:
                break
            r = self._ident.identify(frame)
            conf = confidence(r, cid.MIN_MARGIN, cid.COLOR_MIN_RATIO)
            vote.add(r, conf)
            self.get_logger().info(f'  [{vote.frames}] {r.card if r.confident else "모름"} '
                                   f'({r.method or "-"}, 신뢰도 {conf:.2f}){"" if r.confident else " — " + r.reason}')
        if vote.frames == 0:
            return False, {'error': f'카메라 프레임이 안 들어옴 ({self.get_parameter("color_topic").value})'}
        if vote.conflict:
            return False, {'error': f'서로 다른 카드가 인식됨 {vote.counts} — 카드가 한 장만 보이게 할 것'}
        if not vote.done:
            return False, {'error': f'{vote.frames}프레임 안에 카드를 확정 못 함 (확정 {vote.counts}, 필요 {need})'}
        result, conf = vote.winner()
        info = order_fields(result, skewer)
        info['confidence'] = round(conf, 3)
        return True, info

    def _publish(self, info: dict) -> None:
        m = CardOrder()
        m.stamp = self.get_clock().now().to_msg()
        m.fruits = info['fruits']
        m.confidence = float(info['confidence'])
        m.card_id = info['card_id']
        m.skewer = int(info['skewer'])
        m.other_fruits = info['other_fruits']
        m.method = info['method']
        self._pub.publish(m)
        self._page_pub.publish(String(data=card_page_json(info, self.get_clock().now().nanoseconds / 1e9)))

    def _on_read(self, request, response):
        with self._lock:
            if self._busy:
                response.success, response.message = False, json.dumps({'error': '이미 인식 중'}, ensure_ascii=False)
                return response
            self._busy = True
        try:
            ok, info = self._read()
            if ok:
                self._publish(info)
                self.get_logger().info(f'발행: {info}')
                if bool(self.get_parameter('create_order').value):
                    try:
                        order = create_order(str(self.get_parameter('main_server_url').value), info['fruits'])
                        info['order_id'] = order.get('id')
                        self.get_logger().info(f'주문 생성: {info["order_id"]}')
                    except RuntimeError as e:
                        ok, info['error'] = False, str(e)   # 카드는 발행됐지만 주문은 실패 → 실패로 알린다
                        self.get_logger().error(str(e))
            else:
                self.get_logger().warn(info['error'])
            response.success, response.message = ok, json.dumps(info, ensure_ascii=False)
            return response
        finally:
            with self._lock:
                self._busy = False


def main() -> None:
    rclpy.init()
    node = CardReaderNode()
    ex = MultiThreadedExecutor(num_threads=2)
    ex.add_node(node)
    try:
        ex.spin()
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()
