"""카메라 서버 (PC1): D435 영상을 받아 과일 위치를 구해 인식 결과만 발행한다. 영상 처리는 이 서버에서만 한다.

실제 모드(기본):
  /camera/camera/color/image_raw, /camera/camera/aligned_depth_to_color/image_raw, .../color/camera_info (realsense2_camera)
  → 최신 프레임만 처리(수신·처리·발행 분리, 오래된 프레임은 버림)
  → YOLO 종류 판별 + 색 검증(ok/warn/corrected/uncertain), 가중치가 없으면 색 검출만 + 깊이 → '물체 − TCP' 상대 위치 [m] (카메라 축, 보정 파일 handeye.json 이 있을 때) + 구멍 위치
  → /perception/detections 로 발행. 원본 영상은 밖으로 내보내지 않는다.
  box_pose, lid_state, card_order 는 아직 만들지 않는다 (계획 1-7, 1-8, 1-15 — 방식이 정해진 뒤).
  카메라는 노출을 고정해서 켠다 (ros/vision/camera_exposure.sh fix). 자동이면 색이 변해 검출이 흔들린다.

mock 모드 (mock:=true): 가짜 인식 발행 (검출 10Hz, box_pose 5Hz, lid_state 2Hz, card_order 1Hz). 실제 카메라는 쓰지 않는다.
  ros2 param set /camera_server mock_publish false   # 인식 발행만 멈춘다 (heartbeat 는 계속) — 오래된 인식 시험용
  ros2 param set /camera_server mock_lid OPEN        # 뚜껑 상태 (OPEN | CLOSED)
  ros2 param set /camera_server mock_card_order "[orange, blueberry]"
  card_order 의 다른 필드 (CardOrder.msg 참고). fruits 와 other_fruits 는 인덱스 0 = 막대기 쪽 재료 (0 부터 꽂는다).
  예: 실제 카드 card_20_b 사이클 1 과 같은 값을 흉내 내려면
    ros2 param set /camera_server mock_card_order "[blueberry, pineapple, grape, lemon, dragonfruit]"
    ros2 param set /camera_server mock_card_other_fruits "[kiwi, watermelon, orange, strawberry, starfruit]"
    ros2 param set /camera_server mock_card_id card_20_b
    ros2 param set /camera_server mock_card_skewer 1     # 1 = 번호 옆 꼬치 (사이클 1), 2 = 다른 꼬치 (사이클 2)

공통:
  ros2 param set /camera_server debug_image true     # /perception/debug_image/compressed (낮은 FPS, 압축) 켜고 끄기
Health: rate_hz = 인식 처리 FPS, latency_ms = 프레임 수신 → 결과 발행 지연.
"""
import math
import os
import random
import threading
import time
import uuid
from collections import deque
from pathlib import Path

import cv2
import rclpy
from builtin_interfaces.msg import Time
from glr_interfaces.msg import BoxPose, CardOrder, Detection, DetectionArray, Health, LidState
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy
from sensor_msgs.msg import CameraInfo, CompressedImage, Image

from glr_camera_server.frames import LatestFrames, image_to_bgr, image_to_depth_mm
from glr_camera_server.geometry import Intrinsics, TcpInCamera
from glr_camera_server.pipeline import PerceptionPipeline, draw_overlay

SENSOR_QOS = QoSProfile(depth=1, reliability=ReliabilityPolicy.BEST_EFFORT)
FRAME_ID = 'camera_color_optical_frame'


def _time_msg(t: float) -> Time:
    return Time(sec=int(t), nanosec=int((t - int(t)) * 1e9))


def find_handeye(param: str) -> str:
    """손-눈 보정 파일: 파라미터 > 환경 변수 GLR_HANDEYE > 소스 트리의 ros/vision/handeye.json."""
    if param:
        return param
    if os.environ.get('GLR_HANDEYE'):
        return os.environ['GLR_HANDEYE']
    for parent in Path(__file__).resolve().parents:
        cand = parent / 'ros' / 'vision' / 'handeye.json'
        if cand.is_file():
            return str(cand)
        cand = parent / 'vision' / 'handeye.json'
        if cand.is_file():
            return str(cand)
    return ''


def find_yolo_model(param: str) -> str:
    if param:
        return param
    if os.environ.get('GLR_YOLO_MODEL'):
        return os.environ['GLR_YOLO_MODEL']
    for parent in Path(__file__).resolve().parents:
        for base in (parent / 'ros' / 'vision', parent / 'vision'):
            cand = base / 'runs' / 'fruit10_v2' / 'weights' / 'best.pt'
            if cand.is_file():
                return str(cand)
    return ''


class CameraServerNode(Node):
    def __init__(self) -> None:
        super().__init__('camera_server')
        self.declare_parameter('mock', False)
        self.declare_parameter('mock_publish', True)
        self.declare_parameter('mock_lid', 'CLOSED')
        self.declare_parameter('mock_card_order', ['orange', 'blueberry'])         # CardOrder.fruits (인덱스 0 = 막대기 쪽)
        self.declare_parameter('mock_card_other_fruits', ['kiwi', 'grape'])         # CardOrder.other_fruits (나머지 꼬치)
        self.declare_parameter('mock_card_id', 'mock_card')                        # CardOrder.card_id
        self.declare_parameter('mock_card_skewer', CardOrder.SKEWER_FIRST)         # CardOrder.skewer (1 번호 옆, 2 다른 꼬치)
        self.declare_parameter('color_topic', '/camera/camera/color/image_raw')
        self.declare_parameter('depth_topic', '/camera/camera/aligned_depth_to_color/image_raw')
        self.declare_parameter('camera_info_topic', '/camera/camera/color/camera_info')
        self.declare_parameter('process_width', 848)     # 이 폭으로 줄여 처리 (0 이면 원본). 색 범위는 폭 848 기준으로 맞춰져 있다
        self.declare_parameter('max_hz', 10.0)           # 처리 최대 주기
        self.declare_parameter('handeye_json', '')
        self.declare_parameter('yolo_model', '')          # 비우면 GLR_YOLO_MODEL, 소스 트리 ros/vision/runs/fruit10_v2/weights/best.pt 순으로 찾고, 없으면 색 검출만 한다
        self.declare_parameter('yolo_conf', 0.5)
        self.declare_parameter('yolo_imgsz', 960)
        self.declare_parameter('debug_image', False)
        self.declare_parameter('debug_hz', 5.0)
        self._mock = bool(self.get_parameter('mock').value)
        self._instance_id = uuid.uuid4().hex[:8]
        self._lock = threading.Lock()
        self._times: deque = deque(maxlen=30)            # 결과를 낸 시각 (FPS)
        self._latency_ms = 0.0
        self._pub_health = self.create_publisher(Health, '/health/camera_server', 10)
        self._pub_det = self.create_publisher(DetectionArray, '/perception/detections', 10)
        self._pub_debug = self.create_publisher(CompressedImage, '/perception/debug_image/compressed', 1)
        self.create_timer(1.0, self._beat)
        self._stop = threading.Event()
        if self._mock:
            self._start_mock()
        else:
            self._start_real()
        self.get_logger().info(f'camera_server 시작 (mock={self._mock}, id={self._instance_id})')

    # ---------------- 공통 ----------------
    def _fps(self) -> float:
        now = time.monotonic()
        with self._lock:
            ts = [t for t in self._times if now - t < 2.0]
        return len(ts) / 2.0 if len(ts) < 20 else (len(ts) - 1) / (ts[-1] - ts[0])

    def _beat(self) -> None:
        m = Health()
        m.stamp = self.get_clock().now().to_msg()
        m.node_name, m.instance_id, m.mock = 'camera_server', self._instance_id, self._mock
        m.status, m.rate_hz, m.latency_ms = Health.STATUS_OK, self._fps(), self._latency_ms if self._fps() > 0 else 0.0
        m.detail = 'mock perception' if self._mock else ('yolo + color check' if self._yolo else 'color detector')
        if not self._mock:
            age = self._frames.age()
            if age is None or age > 2.0:
                m.status, m.detail = Health.STATUS_DEGRADED, '카메라 프레임이 안 들어옴 (realsense 노드·USB 확인)'
        self._pub_health.publish(m)

    def _note_published(self, rx_monotonic: float) -> None:
        now = time.monotonic()
        with self._lock:
            self._times.append(now)
        lat = (now - rx_monotonic) * 1000.0
        self._latency_ms = lat if self._latency_ms == 0.0 else 0.8 * self._latency_ms + 0.2 * lat

    # ---------------- 실제 모드 ----------------
    def _start_real(self) -> None:
        self._frames = LatestFrames()
        self._k: Intrinsics | None = None
        self._pipeline: PerceptionPipeline | None = None
        self._yolo = self._load_yolo()
        he = find_handeye(str(self.get_parameter('handeye_json').value))
        self._tcp = TcpInCamera.from_handeye(he) if he else TcpInCamera(None)
        if self._tcp.available:
            self.get_logger().info(f'TCP 기준 상대 위치로 발행 (보정 파일 {he})')
        else:
            self.get_logger().warn('손-눈 보정 파일이 없어 카메라 원점 기준 위치로 발행한다 (tcp_relative=false)')
        self.get_logger().warn('box_pose, lid_state, card_order 는 아직 만들지 않는다 (1-7, 1-8, 1-15)')
        self.create_subscription(Image, str(self.get_parameter('color_topic').value), self._on_color, SENSOR_QOS)
        self.create_subscription(Image, str(self.get_parameter('depth_topic').value), self._on_depth, SENSOR_QOS)
        self.create_subscription(CameraInfo, str(self.get_parameter('camera_info_topic').value), self._on_info, SENSOR_QOS)
        self._last_debug = 0.0
        threading.Thread(target=self._worker, name='perception-worker', daemon=True).start()

    def _load_yolo(self):
        path = find_yolo_model(str(self.get_parameter('yolo_model').value))
        if not path:
            self.get_logger().warn('YOLO 가중치를 못 찾아 색 검출만 한다 (yolo_model 또는 GLR_YOLO_MODEL)')
            return None
        try:
            from glr_camera_server.yolo_detector import YoloDetector
            det = YoloDetector(path, float(self.get_parameter('yolo_conf').value), int(self.get_parameter('yolo_imgsz').value))
        except Exception as e:  # ultralytics 없음, 가중치 손상 등: 서버는 색 검출로 계속 돈다
            self.get_logger().error(f'YOLO 를 못 켜서 색 검출만 한다: {e}')
            return None
        self.get_logger().info(f'YOLO 사용: {path}')
        return det

    def _stamp(self, msg) -> float:
        return msg.header.stamp.sec + msg.header.stamp.nanosec * 1e-9

    def _on_info(self, msg: CameraInfo) -> None:        # 콜백은 가볍게: 변환해서 보관만 한다
        if self._k is None or self._k.width != msg.width:
            self._k = Intrinsics.from_camera_info_k(msg.k, msg.width)
            self._pipeline = None
            self.get_logger().info(f'카메라 내부값: fx {self._k.fx:.1f} fy {self._k.fy:.1f} 폭 {msg.width}')

    def _on_color(self, msg: Image) -> None:
        try:
            self._frames.put_color(image_to_bgr(msg), self._stamp(msg))
        except ValueError as e:
            self.get_logger().error(str(e), throttle_duration_sec=5.0)

    def _on_depth(self, msg: Image) -> None:
        try:
            self._frames.put_depth(image_to_depth_mm(msg), self._stamp(msg))
        except ValueError as e:
            self.get_logger().error(str(e), throttle_duration_sec=5.0)

    def _worker(self) -> None:
        """최신 프레임만 처리한다. 처리가 느리면 그 사이에 온 프레임은 버려진다."""
        next_t = 0.0
        while not self._stop.is_set():
            if self._k is None or time.monotonic() < next_t:
                time.sleep(0.005)
                continue
            frame = self._frames.take()
            if frame is None:
                time.sleep(0.005)
                continue
            next_t = time.monotonic() + 1.0 / max(0.1, float(self.get_parameter('max_hz').value))
            if self._pipeline is None:
                self._pipeline = PerceptionPipeline(self._k, self._tcp, int(self.get_parameter('process_width').value), self._yolo)
            try:
                dets = self._pipeline.process(frame.color, frame.depth)
            except Exception as e:  # 한 프레임의 오류로 서버가 죽지 않게 한다
                self.get_logger().error(f'인식 오류: {e}', throttle_duration_sec=5.0)
                continue
            self._publish_detections(frame.stamp, dets)
            self._note_published(frame.rx)
            if bool(self.get_parameter('debug_image').value):
                self._maybe_debug(frame.color, dets)

    def _publish_detections(self, stamp: float, dets) -> None:
        m = DetectionArray()
        m.stamp, m.frame_id, m.tcp_relative = _time_msg(stamp), FRAME_ID, self._tcp.available
        for d in dets:
            o = Detection()
            o.class_name, o.confidence = d.name, float(d.confidence)   # 색 검출 경로는 확률이 없어 1.0
            o.yolo_class, o.color_class, o.color_status = d.yolo_class, d.color_class, d.status
            o.relative_position.x, o.relative_position.y, o.relative_position.z = (float(v) for v in d.position_m)
            o.hole_visible = d.hole_visible
            if d.hole_visible:
                o.hole_position.x, o.hole_position.y, o.hole_position.z = (float(v) for v in d.hole_position_m)
            m.detections.append(o)
        self._pub_det.publish(m)

    def _maybe_debug(self, bgr, dets) -> None:
        now = time.monotonic()
        if now - self._last_debug < 1.0 / max(0.1, float(self.get_parameter('debug_hz').value)):
            return
        self._last_debug = now
        ok, buf = cv2.imencode('.jpg', draw_overlay(bgr, dets), [cv2.IMWRITE_JPEG_QUALITY, 70])
        if ok:
            out = CompressedImage()
            out.header.stamp, out.header.frame_id, out.format, out.data = self.get_clock().now().to_msg(), FRAME_ID, 'jpeg', buf.tobytes()
            self._pub_debug.publish(out)

    # ---------------- mock 모드 ----------------
    def _start_mock(self) -> None:
        self._frames = LatestFrames()      # 하트비트가 프레임 나이를 보지 않게 (mock 은 건너뜀)
        self._p_box = self.create_publisher(BoxPose, '/perception/box_pose', 10)
        self._p_lid = self.create_publisher(LidState, '/perception/lid_state', 10)
        self._p_card = self.create_publisher(CardOrder, '/perception/card_order', 10)
        self.create_timer(0.1, self._mock_detections)
        self.create_timer(0.2, self._mock_box)
        self.create_timer(0.5, self._mock_lid)
        self.create_timer(1.0, self._mock_card)

    def _publishing(self) -> bool:
        return bool(self.get_parameter('mock_publish').value)

    def _mock_detections(self) -> None:
        if not self._publishing():
            return
        t0 = time.monotonic()
        m = DetectionArray()
        m.stamp, m.frame_id, m.tcp_relative = self.get_clock().now().to_msg(), FRAME_ID, True
        for i, name in enumerate(['orange', 'kiwi', 'dragonfruit', 'blueberry', 'watermelon']):
            d = Detection()
            d.class_name, d.confidence = name, 0.9
            d.relative_position.x = -0.10 + 0.05 * i + random.gauss(0, 0.001)   # TCP 기준 상대 [m]
            d.relative_position.y = 0.02 + random.gauss(0, 0.001)
            d.relative_position.z = 0.25 + random.gauss(0, 0.001)
            d.hole_visible = name in ('orange', 'blueberry')
            if d.hole_visible:
                d.hole_position.x, d.hole_position.y, d.hole_position.z = d.relative_position.x + 0.002, d.relative_position.y, 0.25
            m.detections.append(d)
        self._pub_det.publish(m)
        self._note_published(t0 - 0.02)          # 가짜 지연 약 20 ms

    def _mock_box(self) -> None:
        if not self._publishing():
            return
        m = BoxPose()
        m.stamp = self.get_clock().now().to_msg()
        m.valid, m.confidence = True, 0.95
        m.relative_pose.position.z = 0.30
        m.relative_pose.orientation.w = 1.0
        self._p_box.publish(m)

    def _mock_lid(self) -> None:
        if not self._publishing():
            return
        m = LidState()
        m.stamp = self.get_clock().now().to_msg()
        m.state = LidState.OPEN if str(self.get_parameter('mock_lid').value).upper() == 'OPEN' else LidState.CLOSED
        m.confidence = 0.9
        self._p_lid.publish(m)

    def _mock_card(self) -> None:
        if not self._publishing():
            return
        m = CardOrder()
        m.stamp = self.get_clock().now().to_msg()
        m.fruits = [str(f) for f in self.get_parameter('mock_card_order').value]   # 인덱스 0 = 막대기 쪽 (먼저 꽂음)
        m.confidence = 0.97
        m.card_id = str(self.get_parameter('mock_card_id').value)
        m.skewer = int(self.get_parameter('mock_card_skewer').value)
        m.other_fruits = [str(f) for f in self.get_parameter('mock_card_other_fruits').value]
        m.method = 'mock'
        self._p_card.publish(m)

    def shutdown(self) -> None:
        self._stop.set()


def main() -> None:
    rclpy.init()
    node = CameraServerNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.shutdown()
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
