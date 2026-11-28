"""카메라 서버의 인식 토픽을 구독해 캐시에 넣는다 (제어 도메인).

  /perception/detections (DetectionArray), /perception/box_pose (BoxPose),
  /perception/lid_state (LidState), /perception/card_order (CardOrder)
메시지는 여기서 일반 dict 로 바꿔 저장한다(캐시·API 는 ROS 를 몰라도 된다). 거리는 카메라 기준 상대 위치 [m].
"""
from glr_interfaces.msg import BoxPose, CardOrder, DetectionArray, LidState

from glr_main_server.ros_bridge import DomainRunner
from glr_main_server.state import StatusStore

LID_NAMES = {LidState.UNKNOWN: 'UNKNOWN', LidState.OPEN: 'OPEN', LidState.CLOSED: 'CLOSED'}


def _t(stamp) -> float:
    return stamp.sec + stamp.nanosec * 1e-9


def detections_to_dict(m: DetectionArray) -> dict:
    return {'frame_id': m.frame_id, 'tcp_relative': bool(m.tcp_relative), 'detections': [
        {'class': d.class_name, 'confidence': round(float(d.confidence), 3),
         'relative_position_m': [d.relative_position.x, d.relative_position.y, d.relative_position.z],
         'hole_axis': [d.hole_axis.x, d.hole_axis.y, d.hole_axis.z] if d.has_hole_axis else None,
         'hole_visible': bool(d.hole_visible),
         'color_status': d.color_status, 'yolo_class': d.yolo_class, 'color_class': d.color_class,
         'hole_position_m': [d.hole_position.x, d.hole_position.y, d.hole_position.z] if d.hole_visible else None}
        for d in m.detections]}


def box_pose_to_dict(m: BoxPose) -> dict:
    p = m.relative_pose
    return {'valid': bool(m.valid), 'confidence': round(float(m.confidence), 3),
            'position_m': [p.position.x, p.position.y, p.position.z],
            'orientation_xyzw': [p.orientation.x, p.orientation.y, p.orientation.z, p.orientation.w]}


def card_order_to_dict(m: CardOrder) -> dict:
    # card_id 는 어느 카드인지 화면(Unity)에 보여 줄 때 쓴다. 주문 생성은 fruits 만 쓴다.
    return {'card_id': m.card_id, 'fruits': list(m.fruits), 'confidence': round(float(m.confidence), 3)}


class PerceptionLink:
    def __init__(self, runner: DomainRunner, store: StatusStore, topics: dict[str, str]) -> None:
        c = store.perception
        runner.subscribe(DetectionArray, topics['detections'],
                         lambda m: c.update('detections', detections_to_dict(m), _t(m.stamp)))
        runner.subscribe(BoxPose, topics['box_pose'],
                         lambda m: c.update('box_pose', box_pose_to_dict(m), _t(m.stamp)))
        runner.subscribe(LidState, topics['lid_state'],
                         lambda m: c.update('lid_state', {'state': LID_NAMES.get(m.state, 'UNKNOWN'),
                                                          'confidence': round(float(m.confidence), 3)}, _t(m.stamp)))
        runner.subscribe(CardOrder, topics['card_order'],
                         lambda m: c.update('card_order', card_order_to_dict(m), _t(m.stamp)))
