"""키팅 중 대시보드의 작업자 명령을 따른다. 재료와 재료 사이(팔이 빈손으로 선 자리)에서만 멈춘다.

  PAUSE  → 지금 재료를 다 넣은 뒤 멈춘다. 실제로 멈췄을 때 OPERATOR_PAUSE 를 보낸다
  RESUME → 다시 한다 (OPERATOR_RESUME)
  START  → --wait-start 로 켠 경우에만: 사람이 켜 둔 키팅이 이 명령을 받고 움직이기 시작한다
급할 때의 정지가 아니다. 움직이는 팔은 비상정지 버튼으로 멈춘다.
"""
from __future__ import annotations

import time
from typing import Callable, Iterable

POLL_S = 0.2


class OperatorGate:
    def __init__(self, receive: Callable[[float], Iterable[str]] | None, emit: Callable[[str], None],
                 clock: Callable[[], float] = time.monotonic) -> None:
        """receive(timeout_s) 는 그동안 받은 명령들을 돌려준다. 받을 수 없으면 None 을 넘긴다."""
        self._receive, self._emit, self._clock = receive, emit, clock
        self.paused = False

    @property
    def available(self) -> bool:
        return self._receive is not None

    def _read(self, timeout_s: float) -> list[str]:
        if self._receive is None:
            return []
        try:
            return [command.strip() for command in self._receive(timeout_s)]
        except Exception as e:  # noqa: BLE001  명령을 못 읽어도 하던 일은 안전하게 이어지거나 멈춘 채로 있다
            print(f"[명령] 작업자 명령을 읽지 못했습니다: {e}")
            time.sleep(timeout_s)
            return []

    def _apply(self, commands: Iterable[str]) -> None:
        for command in commands:
            if command == "PAUSE":
                self.paused = True
            elif command == "RESUME":
                self.paused = False

    def wait_start(self, timeout_s: float) -> bool:
        """START 를 기다린다. 기다리기 전에 쌓인 명령은 버린다. 시간 안에 오지 않으면 False."""
        self._read(0.0)
        self.paused = False
        end = self._clock() + timeout_s
        while self._clock() < end:
            if "START" in self._read(POLL_S):
                return True
        return False

    def checkpoint(self) -> bool:
        """멈춰야 하면 RESUME 이 올 때까지 기다린다. 멈췄다가 돌아오면 True."""
        self._apply(self._read(0.0))
        if not self.paused:
            return False
        print("\n[일시정지] 대시보드의 재개를 기다립니다 (끝내려면 Ctrl+C).")
        self._emit("OPERATOR_PAUSE")
        while self.paused:
            self._apply(self._read(POLL_S))
        print("[재개]")
        self._emit("OPERATOR_RESUME")
        return True
