"""대시보드 비상정지(/emergency_stop)로 FR5 동작을 멈춘다 (소프트웨어 정지. 물리 비상정지 버튼이 우선이다).

대시보드의 [비상 정지] → 메인 서버 POST /emergency_stop → /emergency_stop (std_msgs/Bool, 래치) 를 도메인 0·1 에 발행.
2026-12-02 전에는 키팅 쪽에서 이 토픽을 받는 곳이 없어, 대시보드에서 눌러도 팔이 계속 움직였다.

여기 있는 것
  MotionFile  C++ 이동 도구가 읽는 요청 파일(FR5_PAUSE_FILE, src/motion_pause.hpp)의 단 하나의 주인.
              run / pause 는 PauseSwitch(즉시 일시정지)가 바꾸고, stop 은 한 번 쓰면 다시 run 으로 돌아가지 않는다.
              도구는 run 이 아닌 값(stop)을 보면 움직이는 중이면 StopMotion 을 보내고, 새 동작은 보내지 않는다.
  EstopWatch  /emergency_stop 을 따로 도는 스레드에서 받는다 (작업자 명령을 받는 실행기와 섞이지 않게 전용 ROS 컨텍스트).
              true 를 받으면 on_estop() 을 한 번 부른다. 래치 토픽이라 시작할 때 이미 걸려 있어도 곧바로 받는다.

한계: 네트워크·프로세스를 거치는 정지라 물리 비상정지를 대신하지 못한다. 메인 서버가 꺼져 있으면 아무것도 오지 않는다.
"""
from __future__ import annotations

import os
import threading
import time
from pathlib import Path
from typing import Callable, Optional

TOPIC = "/emergency_stop"
DEFAULT_DOMAIN = 1            # 대시보드·메인 서버의 제어 도메인 (state_event.py 와 같다. GLR_STATE_DOMAIN)
POLL_S = 0.1


class MotionFile:
    """요청 파일. stop 은 끈적하다 (한 번 쓰면 run·pause 로 덮어쓰지 않는다)."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.state_path = Path(f"{self.path}.state")
        self.stopped = False
        self._lock = threading.Lock()

    def _write(self, word: str) -> None:
        temp = Path(f"{self.path}.tmp")
        temp.write_text(word + "\n")
        os.replace(temp, self.path)           # 도구가 반쯤 쓴 파일을 읽으면 '그만'으로 본다

    def prepare(self) -> None:
        """실행 시작: run 으로 둔다. 이미 stop 이면 그대로 둔다 (즉시 일시정지를 켜는 PauseSwitch.start 가 다시 불러도)."""
        with self._lock:
            if self.stopped:
                return
            self.state_path.unlink(missing_ok=True)
            self._write("run")

    def set(self, word: str) -> bool:
        """run 또는 pause. 이미 stop 이면 바꾸지 않고 False."""
        with self._lock:
            if self.stopped:
                return False
            self._write(word)
            return True

    def stop(self) -> None:
        with self._lock:
            self.stopped = True
            self._write("stop")

    def arm_state(self) -> str:
        try:
            return self.state_path.read_text().strip()
        except OSError:
            return "unknown"                  # 도구가 알린 적이 없다


def _open_ros(on_value: Callable[[bool], None]) -> tuple[Callable[[float], None], Callable[[], None], Callable[[], int]]:
    """(한 번 돌리기, 닫기, 발행자 수). 전용 컨텍스트·실행기 (다른 스레드의 작업자 명령 수신과 섞이지 않게)."""
    import rclpy
    from rclpy.context import Context
    from rclpy.executors import SingleThreadedExecutor
    from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
    from std_msgs.msg import Bool

    context = Context()
    rclpy.init(context=context, domain_id=int(os.environ.get("GLR_STATE_DOMAIN", DEFAULT_DOMAIN)))
    node = rclpy.create_node("run_kitting_estop", context=context)
    qos = QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.TRANSIENT_LOCAL)
    sub = node.create_subscription(Bool, TOPIC, lambda m: on_value(bool(m.data)), qos)
    executor = SingleThreadedExecutor(context=context)
    executor.add_node(node)

    def close() -> None:
        executor.shutdown()
        node.destroy_node()
        context.try_shutdown()

    return (lambda t: executor.spin_once(timeout_sec=t)), close, (lambda: node.count_publishers(sub.topic_name))


class EstopWatch:
    """/emergency_stop 이 true 가 되면 on_estop() 을 한 번 부른다. opener 는 시험용 (ROS 없이)."""

    def __init__(self, on_estop: Callable[[], None], opener: Callable = _open_ros) -> None:
        self._on_estop = on_estop
        self._opener = opener
        self.triggered = threading.Event()
        self.seen = threading.Event()         # 값을 한 번이라도 받았다 (메인 서버가 떠 있다)
        self._closing = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._spin = self._close = self._publishers = None
        self.error: Optional[str] = None

    def _on_value(self, value: bool) -> None:
        self.seen.set()
        if value and not self.triggered.is_set():
            self.triggered.set()
            self._on_estop()

    def start(self) -> bool:
        """받기 시작한다. ROS 를 열지 못하면 False (키팅은 계속할 수 있지만 대시보드 비상정지는 안 먹는다)."""
        try:
            self._spin, self._close, self._publishers = self._opener(self._on_value)
        except Exception as e:  # noqa: BLE001
            self.error = f"{type(e).__name__}: {e}"
            return False
        self._thread = threading.Thread(target=self._loop, name="estop-watch", daemon=True)
        self._thread.start()
        return True

    def wait_first(self, timeout_s: float) -> bool:
        """래치된 값을 받을 때까지 기다린다 (시작 전에 이미 걸려 있는지 보려고). 받았으면 True."""
        return self.seen.wait(timeout_s)

    def publishers(self) -> int:
        try:
            return int(self._publishers()) if self._publishers else 0
        except Exception:  # noqa: BLE001
            return 0

    def _loop(self) -> None:
        while not self._closing.is_set():
            try:
                self._spin(POLL_S)
            except Exception as e:  # noqa: BLE001  받기가 깨져도 키팅을 죽이지 않는다 (물리 버튼이 우선)
                self.error = f"{type(e).__name__}: {e}"
                print(f"[비상정지 수신] 대시보드 비상정지를 더 받을 수 없습니다: {self.error}")
                return

    def close(self) -> None:
        self._closing.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
        if self._close is not None:
            try:
                self._close()
            except Exception:  # noqa: BLE001
                pass
            self._close = None
