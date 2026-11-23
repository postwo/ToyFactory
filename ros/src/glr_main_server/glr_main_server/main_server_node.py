"""메인 서버 (2단계): domain 두 개를 한 프로세스에서 열고 각각 heartbeat 를 발행한다.

- 두 도메인 모두에 /health/main_server 1Hz 발행
- 같은 도메인에서 다른 instance_id 의 main_server heartbeat 가 보이면
  중복 실행으로 보고 명령 기능을 잠근다 (설계 원칙 1). 3단계에서 FastAPI 가 locked 를 읽는다.
3단계에서 FastAPI 를 이 프로세스에 붙인다.
"""
import logging
import signal
import threading
import time
import uuid

from glr_interfaces.msg import Health

from glr_main_server.config import is_mock, load_config, resolve_domains
from glr_main_server.ros_bridge import DomainRunner, RosBridge

log = logging.getLogger('main_server')


class MainServer:
    def __init__(self, bridge: RosBridge, mock: bool, health_rate_hz: float) -> None:
        self.bridge = bridge
        self.mock = mock
        self.instance_id = uuid.uuid4().hex[:8]
        self.commands_locked = False
        self.lock_reason = ''
        self._lock = threading.Lock()
        for runner in (bridge.limo, bridge.control):
            runner.create_timer(1.0 / health_rate_hz, lambda r=runner: self._beat(r))
            runner.subscribe(Health, '/health/main_server',
                             lambda m, r=runner: self._on_peer_health(r, m))

    def _beat(self, runner: DomainRunner) -> None:
        msg = Health()
        msg.stamp = runner.node.get_clock().now().to_msg()
        msg.node_name = 'main_server'
        msg.instance_id = self.instance_id
        msg.status = Health.STATUS_ERROR if self.commands_locked else Health.STATUS_OK
        msg.mock = self.mock
        msg.detail = self.lock_reason or f'domain={runner.domain_id}'
        runner.publish(Health, '/health/main_server', msg)

    def _on_peer_health(self, runner: DomainRunner, msg: Health) -> None:
        if msg.instance_id == self.instance_id:
            return
        with self._lock:
            if not self.commands_locked:
                self.commands_locked = True
                self.lock_reason = (f'다른 main_server({msg.instance_id}) 가 '
                                    f'domain {runner.domain_id} 에서 실행 중')
                log.error('중복 메인 서버 감지: %s -> 명령 기능 잠금', self.lock_reason)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format='[%(levelname)s] %(name)s: %(message)s')
    cfg = load_config()
    mock = is_mock(cfg)
    domains = resolve_domains(cfg, mock)
    bridge = RosBridge(domains.limo, domains.control)
    server = MainServer(bridge, mock, float(cfg['health']['rate_hz']))
    bridge.start()
    log.info('main_server 시작 mock=%s limo_domain=%d control_domain=%d id=%s',
             mock, domains.limo, domains.control, server.instance_id)
    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    try:
        while not stop.is_set():
            time.sleep(0.2)
    finally:
        bridge.shutdown()


if __name__ == '__main__':
    main()
