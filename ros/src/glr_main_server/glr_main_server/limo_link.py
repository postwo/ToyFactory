"""LIMO 도메인 연동: 상태 수신과 명령 송신.

LIMO 쪽 상태 머신(limo_state_machine)의 기존 입력 토픽을 그대로 쓴다.
  출발  : /handover_event (HANDED_OVER)   — IDLE 에서 DRIVING
  복귀  : /suction_status (status=DONE)   — DOCKED 에서 REVERSING
  정지  : /start_drive (false)            — 어느 상태든 IDLE
수신: /limo_state(String, 0.5초 주기 = heartbeat), /station(마커 위치), /limo_status(배터리·오류)
"""
import logging

from builtin_interfaces.msg import Time
from limo_msgs.msg import HandoverEvent, LimoStatus, StationMarker, SuctionStatus
from rclpy.qos import QoSProfile, ReliabilityPolicy
from std_msgs.msg import Bool, String

from glr_main_server.ros_bridge import DomainRunner
from glr_main_server.state import StatusStore

log = logging.getLogger('main_server.limo')
BEST_EFFORT = QoSProfile(depth=1, reliability=ReliabilityPolicy.BEST_EFFORT)


class LimoLink:
    def __init__(self, runner: DomainRunner, store: StatusStore, topics: dict[str, str]) -> None:
        self.runner = runner
        self.topics = topics
        self.store = store
        runner.subscribe(String, topics['limo_state'], lambda m: store.on_limo_state(m.data))
        runner.subscribe(StationMarker, topics['station'], self._on_station, BEST_EFFORT)
        runner.subscribe(LimoStatus, topics['limo_status'],
                         lambda m: store.on_limo_status(m.battery_voltage, m.error_code),
                         BEST_EFFORT)

    def _on_station(self, m: StationMarker) -> None:
        if m.found:
            self.store.on_station(int(m.marker_id), m.x, m.y, m.yaw)

    def _now(self) -> Time:
        return self.runner.node.get_clock().now().to_msg()

    def command(self, action: str) -> None:
        r = self.runner
        if action == 'depart':
            r.publish(HandoverEvent, self.topics['handover_event'],
                      HandoverEvent(stamp=self._now(), event=HandoverEvent.HANDED_OVER))
        elif action == 'return':
            r.publish(SuctionStatus, self.topics['suction_status'],
                      SuctionStatus(stamp=self._now(), request_id='main_server',
                                    status=SuctionStatus.DONE, step='HOME',
                                    pick_error_m=float('nan')))
        elif action == 'stop':
            r.publish(Bool, self.topics['start_drive'], Bool(data=False))
        else:
            raise ValueError(f'알 수 없는 LIMO 명령: {action}')
        log.info('LIMO 명령 전송: %s', action)
