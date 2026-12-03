"""대시보드의 정지·재개를 팔이 움직이는 중에도 바로 전한다 (run_kitting --immediate-pause).

명령을 따로 도는 스레드에서 받아 요청 파일에 쓰고, C++ 이동 도구(src/motion_pause.hpp)가 읽어 컨트롤러를
멈추거나 잇는다. 도구는 <파일>.state 에 moving / paused / idle 을 알린다.
OPERATOR_PAUSE 는 팔이 실제로 서 있을 때(paused 또는 idle)만 보낸다.
닫을 때는 stop 을 써서, 멈춰 있던 동작이 저절로 이어지지 않게 한다.
요청 파일은 estop.MotionFile 하나가 쓴다: 대시보드 비상정지가 쓴 stop 을 RESUME 이 run 으로 되돌리지 못한다.
비상정지가 아니다. 위험하면 비상정지 버튼을 누른다.
"""
from __future__ import annotations

import os
import threading
import time
from pathlib import Path
from typing import Callable, Iterable

from estop import MotionFile

POLL_S = 0.1


class PauseSwitch:
    """OperatorGate 와 같은 checkpoint() 를 가진다."""

    def __init__(self, path: Path | MotionFile, receive: Callable[[float], Iterable[str]], emit: Callable[[str], None]) -> None:
        self.file = path if isinstance(path, MotionFile) else MotionFile(Path(path))
        self.path = self.file.path
        self.state_path = self.file.state_path
        self._receive, self._emit = receive, emit
        self.paused = False
        self._announced = False
        self._closing = threading.Event()
        self._thread: threading.Thread | None = None

    def _write(self, word: str) -> bool:
        return self.file.set(word)

    def _arm_state(self) -> str:
        return self.file.arm_state()

    def prepare(self) -> None:
        self.file.prepare()

    def start(self) -> None:
        self.prepare()
        self._thread = threading.Thread(target=self._loop, name="pause-switch", daemon=True)
        self._thread.start()

    def step(self, commands: Iterable[str]) -> None:
        for command in (c.strip() for c in commands):
            if command == "PAUSE" and not self.paused:
                if not self._write("pause"):
                    continue                  # 이미 비상정지(stop): 바꾸지 않는다
                self.paused = True
                print("\n[일시정지] 요청함")
            elif command == "RESUME" and self.paused:
                if not self._write("run"):
                    continue                  # 비상정지 뒤에는 재개하지 않는다
                self.paused = False
                print("[재개] 요청함")
                if self._announced:
                    self._announced = False
                    self._emit("OPERATOR_RESUME")
        if self.paused and not self._announced and self._arm_state() in ("paused", "idle"):
            self._announced = True
            self._emit("OPERATOR_PAUSE")

    def _loop(self) -> None:
        while not self._closing.is_set():
            try:
                self.step(self._receive(POLL_S))
            except Exception as e:  # noqa: BLE001  명령을 못 읽어도 지금 상태(멈춤/계속)를 지킨다
                print(f"[명령] 작업자 명령을 처리하지 못했습니다: {e}")
                time.sleep(POLL_S)

    def checkpoint(self) -> bool:
        """재료 사이에서: 정지 중이면 재개까지 기다린다. 기다렸으면 True."""
        if not self.paused:
            return False
        while self.paused:
            time.sleep(POLL_S)
        return True

    def close(self) -> None:
        self._closing.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
        self.file.stop()
