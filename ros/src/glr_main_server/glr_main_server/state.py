"""스레드 안전 상태 저장소.

ROS 콜백 스레드가 쓰고(FastAPI 이벤트 루프 스레드가 읽는다), 모든 접근은 lock 안에서 한다.
"""
import threading
import time
from dataclasses import dataclass, field
from typing import Any

from glr_main_server.perception_cache import PerceptionCache

WATCHED = ('camera_server', 'control')   # heartbeat 로 감시하는 서버


@dataclass
class ServerInfo:
    last_seen: float | None = None       # monotonic
    status: int = 0
    rate_hz: float = 0.0
    latency_ms: float = 0.0
    mock: bool = False
    detail: str = ''


@dataclass
class LimoInfo:
    last_seen: float | None = None       # /limo_state 마지막 수신 (heartbeat 겸용)
    state: str | None = None             # IDLE / DRIVING / DOCKED / REVERSING
    battery_v: float | None = None
    error_code: int | None = None
    station: dict[str, float] | None = None   # 마지막으로 마커가 보인 값 {id,x,y,yaw}
    arrival: dict[str, Any] | None = None     # DOCKED 가 된 순간의 정지 위치 오차


@dataclass
class StatusStore:
    mock: bool
    health_timeout_s: float
    domains: dict[str, int]
    ai_server_url: str
    instance_id: str = ''
    estop: bool = False
    commands_locked: bool = False
    lock_reason: str = ''
    peer_last_seen: float | None = None  # 다른 main_server heartbeat
    limo_stations: dict[str, str] = field(default_factory=dict)   # 스테이션 → depart|return
    arrival_tol_x_mm: float = 20.0
    arrival_tol_yaw_deg: float = 5.0
    fr5_clear: bool = False              # FR5 가 작업 영역에서 빠졌는가 (인터록)
    limo: LimoInfo = field(default_factory=LimoInfo)
    perception: PerceptionCache = field(default_factory=PerceptionCache)   # 카메라 서버의 최신 인식 결과
    order_view: dict[str, Any] | None = None   # 진행 중(또는 마지막) 주문 요약, OrderManager 가 갱신
    sim_down: set[str] = field(default_factory=set)   # mock: 죽은 척하는 서버
    servers: dict[str, ServerInfo] = field(
        default_factory=lambda: {n: ServerInfo() for n in WATCHED})
    _lock: threading.Lock = field(default_factory=threading.Lock)

    # ---- ROS 콜백 쪽 ----
    def on_health(self, name: str, status: int, rate_hz: float, latency_ms: float,
                  mock: bool, detail: str) -> None:
        with self._lock:
            if name not in self.servers or name in self.sim_down:
                return
            s = self.servers[name]
            s.last_seen = time.monotonic()
            s.status, s.rate_hz, s.latency_ms = status, rate_hz, latency_ms
            s.mock, s.detail = mock, detail

    def on_limo_state(self, state: str) -> None:
        with self._lock:
            prev = self.limo.state
            self.limo.last_seen = time.monotonic()
            self.limo.state = state
            if state == 'DOCKED' and prev != 'DOCKED':
                self.limo.arrival = self._make_arrival()
            elif state in ('DRIVING', 'REVERSING'):
                self.limo.arrival = None

    def _make_arrival(self) -> dict[str, Any]:
        st = self.limo.station
        if st is None:
            return {'measured': False}
        # station_node 의 yaw 는 마커를 정면으로 볼 때 ±180° 다 (LIMO 상태 머신의 docking_yaw_offset_rad 와 같다).
        # 정면에서 틀어진 각(-180~180°)으로 바꿔서 알리고 판정한다.
        x_mm, yaw_deg = st['x'] * 1000.0, (st['yaw'] * 57.29578) % 360.0 - 180.0
        return {'measured': True, 'marker_id': int(st['id']),
                'x_mm': round(x_mm, 1), 'y_mm': round(st['y'] * 1000.0, 1),
                'yaw_deg': round(yaw_deg, 2),
                'within_tolerance': abs(x_mm) <= self.arrival_tol_x_mm
                and abs(yaw_deg) <= self.arrival_tol_yaw_deg}

    def on_station(self, marker_id: int, x: float, y: float, yaw: float) -> None:
        with self._lock:
            self.limo.station = {'id': marker_id, 'x': x, 'y': y, 'yaw': yaw}

    def on_limo_status(self, battery_v: float, error_code: int) -> None:
        with self._lock:
            self.limo.battery_v, self.limo.error_code = battery_v, error_code

    def limo_online(self) -> bool:
        with self._lock:
            return self._limo_online(time.monotonic())

    def _limo_online(self, now: float) -> bool:
        return (self.limo.last_seen is not None
                and now - self.limo.last_seen <= self.health_timeout_s)

    def limo_state(self) -> str | None:
        with self._lock:
            return self.limo.state if self._limo_online(time.monotonic()) else None

    def set_order_view(self, view: dict[str, Any] | None) -> None:
        with self._lock:
            self.order_view = view

    def set_fr5_clear(self, value: bool) -> None:
        with self._lock:
            self.fr5_clear = value

    def on_peer_main(self, peer_id: str, domain_id: int) -> None:
        with self._lock:
            self.peer_last_seen = time.monotonic()
            if not self.commands_locked:
                self.commands_locked = True
                self.lock_reason = f'다른 main_server({peer_id}) 가 domain {domain_id} 에서 실행 중'

    # ---- API 쪽 ----
    def set_estop(self, value: bool) -> None:
        with self._lock:
            self.estop = value

    def reset(self) -> dict[str, Any]:
        """비상 정지 해제. 중복 메인 서버 잠금은 상대 heartbeat 가 사라졌을 때만 푼다."""
        with self._lock:
            self.estop = False
            peer_gone = (self.peer_last_seen is None
                         or time.monotonic() - self.peer_last_seen > self.health_timeout_s)
            if self.commands_locked and peer_gone:
                self.commands_locked = False
                self.lock_reason = ''
            return {'estop': self.estop, 'commands_locked': self.commands_locked}

    def sim_fail(self, name: str, down: bool) -> bool:
        with self._lock:
            if name not in self.servers:
                return False
            if down:
                self.sim_down.add(name)
                self.servers[name] = ServerInfo()
            else:
                self.sim_down.discard(name)
            return True

    def snapshot(self) -> dict[str, Any]:
        now = time.monotonic()
        with self._lock:
            servers: dict[str, Any] = {}
            for n, s in self.servers.items():
                age = None if s.last_seen is None else now - s.last_seen
                servers[n] = {
                    'online': age is not None and age <= self.health_timeout_s,
                    'age_s': None if age is None else round(age, 2),
                    'status': s.status, 'rate_hz': s.rate_hz, 'latency_ms': s.latency_ms,
                    'mock': s.mock, 'detail': s.detail,
                    'simulated_down': n in self.sim_down,
                }
            servers['main_server'] = {'online': True, 'id': self.instance_id}
            # LIMO·AI 서버는 7단계·5단계에서 연결한다.
            limo_online = self._limo_online(now)
            servers['limo'] = {
                'online': limo_online,
                'age_s': None if self.limo.last_seen is None else round(now - self.limo.last_seen, 2),
                'state': self.limo.state if limo_online else None,
                'battery_v': self.limo.battery_v, 'error_code': self.limo.error_code,
                'arrival': self.limo.arrival,
            }
            servers['ai_server'] = {'url': self.ai_server_url, 'connected': None,
                                    'detail': '5단계에서 연결'}
            required_down = [n for n in (*WATCHED, 'limo') if not servers[n]['online']]
            return {
                'mock': self.mock,
                'domains': self.domains,
                'estop': self.estop,
                'commands_locked': self.commands_locked,
                'lock_reason': self.lock_reason,
                'degraded_servers': required_down,
                'servers': servers,
                'perception': self.perception.summary(),
                'order': self.order_view,
                'interlock': {'fr5_clear': self.fr5_clear,
                              'limo_state': servers['limo']['state']},
            }
