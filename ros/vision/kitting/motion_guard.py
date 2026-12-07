"""꼬챙이 단계의 대시보드 일시정지·재개·비상정지 (소프트웨어 정지. 물리 비상정지 버튼이 우선이다).

키팅(run_kitting)과 같은 요청 파일(FR5_PAUSE_FILE, estop.MotionFile)을 쓴다: C++ 이동 도구가 읽어 움직이는 중에도 멈춘다.
그리퍼 도구와 Python 코드는 파일을 읽지 않으므로, 팔·그리퍼 명령을 보내기 전에 gate() 를 부른다.

  주인(own)    요청 파일을 만들고 /emergency_stop 과 작업자 명령(PAUSE·RESUME)을 받아 파일에 쓴다.
  따름(follow) 부모(kitting_skewer)가 만든 파일을 환경 변수로 물려받는다. 파일이 stop 이 되면 자기 주 스레드를 끊는다.
자식 프로세스가 도는 동안(child_running)에는 주인이 자기 주 스레드를 끊지 않는다: 끊으면 자식이 정리하지 못하고 죽는다.
"""
from __future__ import annotations

import _thread
import os
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Callable, Iterable, Iterator, Optional

import estop as ES
from pause_switch import PauseSwitch

PATH_ENV, OWNER_ENV, SHARED_ENV = "FR5_PAUSE_FILE", "FR5_PAUSE_OWNER", "GLR_MOTION_GUARD"
POLL_S = 0.1
ESTOP_FIRST_WAIT_S = 1.5
ESTOP_CODE = "ESTOP_DASHBOARD"
CHILD = threading.Event()


class Stopped(RuntimeError):
    """정지(stop) 요청이 있어 팔에 명령을 보내지 않는다."""


def _word(path: str) -> str:
    try:
        return Path(path).read_text().strip()
    except OSError:
        return "stop"                       # 요청을 알 수 없으면 움직이지 않는다 (motion_pause.hpp 와 같다)


def active() -> bool:
    return bool(os.environ.get(PATH_ENV))


def stopped() -> bool:
    path = os.environ.get(PATH_ENV)
    return bool(path) and _word(path) not in ("run", "pause")


def gate(sleep: Callable[[float], None] = time.sleep) -> None:
    """팔·그리퍼 명령 직전에 부른다. 일시정지면 재개까지 기다리고, 정지면 Stopped. 요청 파일이 없으면 아무것도 하지 않는다."""
    path = os.environ.get(PATH_ENV)
    if not path:
        return
    said = False
    while True:
        word = _word(path)
        if word == "run":
            return
        if word != "pause":
            raise Stopped("대시보드 정지 요청이라 팔에 명령을 보내지 않습니다")
        if not said:
            print("\n[일시정지] 재개를 기다립니다", flush=True)
            said = True
        sleep(POLL_S)


@contextmanager
def child_running() -> Iterator[None]:
    CHILD.set()
    try:
        yield
    finally:
        CHILD.clear()


class _Owner:
    def __init__(self, path: Path, receive: Optional[Callable[[float], Iterable[str]]], emit: Callable[[str], None],
                 interrupt: Callable[[], None], watch_factory: Callable) -> None:
        path = Path(path).resolve()
        path.parent.mkdir(parents=True, exist_ok=True)
        self.motion = ES.MotionFile(path)
        self.motion.prepare()
        self._ready = False
        self._switch: Optional[PauseSwitch] = None

        def on_estop() -> None:
            self.motion.stop()
            print("\n[비상정지] 대시보드 비상정지 → 움직이던 동작을 멈추고 꼬챙이 작업을 끝냅니다.", flush=True)
            if self._ready and not CHILD.is_set():
                interrupt()

        self._watch = watch_factory(on_estop)
        if not self._watch.start():
            print(f"[주의] 대시보드 비상정지를 받을 수 없습니다 ({self._watch.error}). 물리 비상정지 버튼만 쓸 수 있습니다.")
        elif not self._watch.wait_first(ESTOP_FIRST_WAIT_S):
            print("[주의] 대시보드 비상정지 상태를 받지 못했습니다 (메인 서버 확인). 지금은 물리 비상정지 버튼을 쓰세요.")
        if receive is None:
            print("[주의] 작업자 명령을 받을 수 없어 대시보드 일시정지가 동작하지 않습니다.")
        else:
            receive(0.0)                    # 앞 단계에서 쌓인 옛 명령은 버린다
            self._switch = PauseSwitch(self.motion, receive, emit)
            self._switch.start()
        if not self.motion.stopped:
            self.motion.state_path.write_text("idle\n")      # 첫 이동 전에 정지해도 '멈춤'을 알릴 수 있게
        os.environ[PATH_ENV] = str(path)
        os.environ[OWNER_ENV] = str(os.getpid())             # 이 프로세스가 죽으면 도구가 pause 에 묶이지 않고 멈춘다
        os.environ[SHARED_ENV] = "1"
        self._ready = True
        if self._watch.triggered.is_set():
            self.close()
            raise Stopped("대시보드 비상정지가 걸려 있어 시작하지 않습니다")

    def close(self) -> None:
        self._ready = False
        self._watch.close()
        if self._switch is not None:
            self._switch.close()            # stop 을 써서 멈춰 있던 동작이 저절로 이어지지 않게 한다
        else:
            self.motion.stop()
        for name in (PATH_ENV, OWNER_ENV, SHARED_ENV):
            os.environ.pop(name, None)


class _Follower:
    def __init__(self, interrupt: Callable[[], None]) -> None:
        if stopped():
            raise Stopped("대시보드 정지 요청이 걸려 있어 시작하지 않습니다")
        self._closing = threading.Event()

        def watch() -> None:
            while not self._closing.wait(POLL_S):
                if stopped():
                    if not self._closing.is_set():
                        interrupt()
                    return

        self._thread = threading.Thread(target=watch, name="motion-guard", daemon=True)
        self._thread.start()

    def close(self) -> None:
        self._closing.set()
        self._thread.join(timeout=2.0)


def attach(path: Path, receive: Optional[Callable[[float], Iterable[str]]], emit: Callable[[str], None],
           interrupt: Callable[[], None] = _thread.interrupt_main, watch_factory: Callable = ES.EstopWatch):
    """부모가 만든 요청 파일이 있으면 따르고, 없으면 path 에 만들어 주인이 된다. 돌려준 것은 끝날 때 close()."""
    if os.environ.get(SHARED_ENV) and active():
        return _Follower(interrupt)
    return _Owner(path, receive, emit, interrupt, watch_factory)
