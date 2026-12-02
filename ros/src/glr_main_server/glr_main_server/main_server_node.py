"""메인 서버 (3단계): 두 도메인 ROS 브리지 + FastAPI(:8000) 를 한 프로세스에서 실행한다.

- 두 도메인에 /health/main_server 1Hz 발행, 같은 도메인의 다른 main_server 감지 시 명령 잠금
- LIMO 도메인의 /limo_state(heartbeat 겸용), /station, /limo_status 를 구독 (limo_link.py)
- 제어 도메인의 /perception/* (perception_link.py) 를 캐시에 넣는다
- 제어 도메인의 /health/camera_server, /health/control 을 구독해 /status 에 반영
- 비상 정지: 두 도메인에 /emergency_stop(래치) 발행. 제어도 직접 구독한다.
메인 서버는 mock 이면 실제 도메인(0/1)에 연결하지 않는다.
"""
import json
import logging
import threading
import uuid

import uvicorn
from glr_interfaces.msg import Health
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
from std_msgs.msg import Bool, String

from glr_main_server import operator_commands
from glr_main_server.api import create_app
from glr_main_server.limo_link import LimoLink
from glr_main_server.order_log import OrderLog
from glr_main_server.perception_link import PerceptionLink
from glr_main_server.skewer_relay import SkewerRelay
from glr_main_server.skills import MockSkillRunner, UnavailableSkillRunner
from glr_main_server.state_machine import OrderManager, StepPolicy
from glr_main_server.config import is_mock, load_config, resolve_domains
from glr_main_server.ros_bridge import DomainRunner, RosBridge
from glr_main_server.state import WATCHED, StatusStore

log = logging.getLogger('main_server')

# 늦게 켜진 노드도 마지막 비상 정지 상태를 받도록 래치(transient_local)
ESTOP_QOS = QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE,
                       durability=DurabilityPolicy.TRANSIENT_LOCAL)


class MainServer:
    def __init__(self, bridge: RosBridge, store: StatusStore, health_rate_hz: float,
                 topics: dict[str, str]) -> None:
        self.bridge = bridge
        self.estop_topic = topics['emergency_stop']
        self.state_event_topic = topics['state_event']
        self.store = store
        self.instance_id = store.instance_id
        self.limo = LimoLink(bridge.limo, store, topics)
        self.perception = PerceptionLink(bridge.control, store, topics)   # 인식 토픽은 제어 도메인(카메라 서버)
        for runner in (bridge.limo, bridge.control):
            runner.create_timer(1.0 / health_rate_hz, lambda r=runner: self._beat(r))
            runner.subscribe(Health, '/health/main_server',
                             lambda m, r=runner: self._on_main_health(r, m))
        for name in WATCHED:   # 카메라·제어는 제어 도메인에서 본다
            bridge.control.subscribe(Health, f'/health/{name}', self._on_health)

    def _beat(self, runner: DomainRunner) -> None:
        msg = Health()
        msg.stamp = runner.node.get_clock().now().to_msg()
        msg.node_name = 'main_server'
        msg.instance_id = self.instance_id
        msg.status = Health.STATUS_ERROR if self.store.commands_locked else Health.STATUS_OK
        msg.mock = self.store.mock
        msg.detail = self.store.lock_reason or f'domain={runner.domain_id}'
        runner.publish(Health, '/health/main_server', msg)

    def _on_main_health(self, runner: DomainRunner, msg: Health) -> None:
        if msg.instance_id != self.instance_id:
            if not self.store.commands_locked:
                log.error('중복 메인 서버 감지(%s, domain %d) -> 명령 기능 잠금',
                          msg.instance_id, runner.domain_id)
            self.store.on_peer_main(msg.instance_id, runner.domain_id)

    def _on_health(self, msg: Health) -> None:
        self.store.on_health(msg.node_name, msg.status, msg.rate_hz, msg.latency_ms,
                             msg.mock, msg.detail)

    def publish_state_event(self, event: dict) -> None:
        """대시보드가 보는 도메인(제어)에 진행 사건을 보낸다."""
        self.bridge.control.publish(String, self.state_event_topic, String(data=json.dumps(event, ensure_ascii=False)))

    def listen_operator(self, topic: str, orders: OrderManager) -> None:
        """대시보드(제어 도메인)의 작업자 명령을 받는다. 지난 명령은 다시 받지 않는다(래치 아님)."""
        self.bridge.control.subscribe(String, topic, lambda m: operator_commands.handle(m.data, orders))

    def start_skewer_relay(self, topics: dict[str, str], limits: dict[str, float]) -> SkewerRelay:
        """키팅 끝 -> LIMO 출발·도착 -> 꼬치 시작 -> 복귀 중계 (skewer_relay.py). 모두 제어 도메인."""
        control = self.bridge.control
        names = {'start': topics['skewer_start'], 'limo_home': topics['skewer_limo_home'], 'status': topics['skewer_status']}
        relay = SkewerRelay(self.store, self.limo.command, self.publish_state_event,
                            lambda key, body: control.publish(String, names[key], String(data=json.dumps(body, ensure_ascii=False))),
                            **{k: float(v) for k, v in limits.items()})
        latched = QoSProfile(depth=20, reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.TRANSIENT_LOCAL)
        control.subscribe(String, topics['kitbox_complete'], lambda m: relay.on_kitbox_complete(m.data), latched)
        control.subscribe(String, topics['skewer_arm_clear'], lambda m: relay.on_arm_clear(m.data))
        control.create_timer(0.5, relay.tick)
        return relay

    def publish_estop(self, value: bool) -> None:
        for runner in (self.bridge.limo, self.bridge.control):
            runner.publish(Bool, self.estop_topic, Bool(data=value), ESTOP_QOS)
        if value:   # LIMO 상태 머신의 기존 정지 훅도 함께 쓴다 (구버전 LIMO 상태 머신 대비)
            self.limo.command('stop')
        log.warning('비상 정지 %s 발행 (두 도메인)', '걸림' if value else '해제')


def main() -> None:
    logging.basicConfig(level=logging.INFO, format='[%(levelname)s] %(name)s: %(message)s')
    cfg = load_config()
    mock = is_mock(cfg)
    domains = resolve_domains(cfg, mock)
    api_cfg = cfg['main_server']
    store = StatusStore(
        mock=mock, health_timeout_s=float(cfg['health']['timeout_s']),
        domains={'limo': domains.limo, 'control': domains.control},
        ai_server_url=cfg['network']['ai_server_url'], instance_id=uuid.uuid4().hex[:8],
        limo_stations={n: v['action'] for n, v in cfg['limo']['stations'].items()},
        arrival_tol_x_mm=float(cfg['limo']['arrival_tol_x_mm']),
        arrival_tol_yaw_deg=float(cfg['limo']['arrival_tol_yaw_deg']))
    store.perception.max_age_s = float(cfg['safety']['perception_max_age_s'])
    store.perception.limits['card_order'] = float(cfg['workflow']['card_order_max_age_s'])
    bridge = RosBridge(domains.limo, domains.control)
    server = MainServer(bridge, store, float(cfg['health']['rate_hz']), cfg['topics'])
    wf = cfg['workflow']
    policies = {name: StepPolicy(**p) for name, p in wf['steps'].items()}
    runner = (MockSkillRunner(float(wf['mock']['skill_duration_s']), wf['mock'].get('error_mm'))
              if mock else UnavailableSkillRunner())
    orders = OrderManager(store, runner, server.limo.command, OrderLog(wf['log_dir']), policies,
                          list(wf['fruits']), close_lid=bool(wf['close_lid']),
                          needs_perception=wf.get('needs_perception'),
                          perception_wait_s=float(wf['perception_wait_s']),
                          on_event=server.publish_state_event)
    server.listen_operator(cfg['topics']['operator_command'], orders)
    server.start_skewer_relay(cfg['topics'], cfg['skewer_relay'])
    app = create_app(store, server.publish_estop, limo_cmd=server.limo.command, orders=orders,
                     mock_runner=runner if mock else None)
    bridge.start()
    log.info('main_server 시작 mock=%s limo_domain=%d control_domain=%d id=%s api=%s:%d',
             mock, domains.limo, domains.control, store.instance_id,
             api_cfg['host'], api_cfg['port'])
    try:
        uvicorn.run(app, host=api_cfg['host'], port=int(api_cfg['port']), log_level='warning')
    finally:
        orders.shutdown()
        bridge.shutdown()


if __name__ == '__main__':
    main()
