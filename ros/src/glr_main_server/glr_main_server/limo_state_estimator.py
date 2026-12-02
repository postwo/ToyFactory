"""LIMO 가 이미 내보내는 토픽만 보고 LIMO 상태 머신의 상태(IDLE/DRIVING/DOCKED/REVERSING)를 추정한다. ROS 와 무관한 순수 코드.

LIMO 쪽 코드는 바꾸지 않는다. 실제 limo_state_machine 은 /limo_state 를 내지 않지만 아래를 내보낸다.
  /state_event   출발할 때 DRIVING, 마커 앞에 서면 ARRIVED (OPERATOR_PAUSE/RESUME 도)
  /cmd_vel       50 ms 마다 속도 명령 (서 있을 때는 0, 후진 중에는 linear.x < 0)  -> 살아 있다는 신호도 겸한다
  /suction_status  DOCKED 일 때 DONE 이 오면 LIMO 가 후진을 시작한다 (LIMO 의 후진 조건과 같다)
  /start_drive   false 이면 LIMO 가 바로 IDLE 로 선다

추정 규칙 (LIMO 상태 머신의 전이를 그대로 따라간다)
  DRIVING   : /state_event DRIVING.   움직임 없이 driving_stall_s 지나면 IDLE (라인을 잃거나 멈춤)
  DOCKED    : /state_event ARRIVED
  REVERSING : DOCKED 에서 suction DONE.  후진하다가 멈춰 settle_s 지나면 IDLE, 후진이 안 보이면 reverse_start_timeout_s 뒤 IDLE
  IDLE      : 처음 시작할 때(출발선에 있다고 본다), 위 종료 조건, /start_drive false
작업자 정지(OPERATOR_PAUSE) 중에는 속도가 0 이어도 멈춘 것으로 세지 않는다.

시작할 때 LIMO 가 사실은 DRIVING·DOCKED 였다면 IDLE 로 잘못 보인다. LIMO 쪽이 출발은 IDLE 에서만, 후진은 DOCKED 에서만
받으므로 잘못 보낸 명령은 LIMO 가 무시한다.
"""
import json
import time
from typing import Callable

IDLE, DRIVING, DOCKED, REVERSING = 'IDLE', 'DRIVING', 'DOCKED', 'REVERSING'


class LimoStateEstimator:
    def __init__(self, clock: Callable[[], float] = time.monotonic, settle_s: float = 1.0,
                 reverse_start_timeout_s: float = 5.0, driving_stall_s: float = 4.0,
                 alive_timeout_s: float = 2.0, move_eps: float = 0.01) -> None:
        self._clock = clock
        self.settle_s, self.reverse_start_timeout_s = settle_s, reverse_start_timeout_s
        self.driving_stall_s, self.alive_timeout_s, self.move_eps = driving_stall_s, alive_timeout_s, move_eps
        self.state = IDLE
        self._since = clock()
        self._last_cmd = None
        self._last_moving = clock()
        self._saw_reverse = False
        self._paused = False

    # ---- 입력 ----
    def _enter(self, state: str) -> None:
        self.state, self._since = state, self._clock()
        self._last_moving = self._since
        self._saw_reverse = False

    def on_state_event(self, text: str) -> None:
        try:
            code = json.loads(text).get('code')
        except (TypeError, ValueError, AttributeError):
            return
        if code == 'DRIVING':
            self._enter(DRIVING)
        elif code == 'ARRIVED':
            self._enter(DOCKED)
        elif code == 'OPERATOR_PAUSE':
            self._paused = True
        elif code == 'OPERATOR_RESUME':
            self._paused = False
            self._last_moving = self._clock()

    def on_suction_done(self) -> None:
        if self.state == DOCKED:             # LIMO 와 같은 조건: DOCKED 일 때 들어온 DONE 만 후진을 시작시킨다
            self._enter(REVERSING)

    def on_stop_signal(self) -> None:
        self._enter(IDLE)

    def on_cmd_vel(self, linear_x: float, angular_z: float) -> None:
        now = self._clock()
        self._last_cmd = now
        if abs(linear_x) > self.move_eps or abs(angular_z) > self.move_eps:
            self._last_moving = now
        if linear_x < -self.move_eps and self.state == REVERSING:
            self._saw_reverse = True

    # ---- 판단 ----
    def alive(self) -> bool:
        return self._last_cmd is not None and self._clock() - self._last_cmd <= self.alive_timeout_s

    def update(self) -> str:
        """시간이 지나서 바뀌는 상태를 반영하고 지금 상태를 돌려준다."""
        now = self._clock()
        if self._paused:                      # 정지 중에는 시간이 흐르지 않은 것으로 본다
            self._last_moving = now
            self._since = now
            return self.state
        if self.state == DRIVING and now - max(self._last_moving, self._since) > self.driving_stall_s:
            self._enter(IDLE)
        elif self.state == REVERSING:
            if self._saw_reverse and now - self._last_moving >= self.settle_s:
                self._enter(IDLE)
            elif not self._saw_reverse and now - self._since > self.reverse_start_timeout_s:
                self._enter(IDLE)
        return self.state
