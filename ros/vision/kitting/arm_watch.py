"""라이브 화면(live_workbox)용: 지금 팔이 칸을 계산하는 자세에 멈춰 있는지 본다.

2026-12-03 사용자 결정 (라이브 화면 칸 위치가 틀어진 일):
  키트박스 모드는 팔이 늘 scan_kitbox_r 에 있다고 가정하고 칸을 맞췄다. 키팅이 팔을 움직이는 동안 찍힌 화면으로 맞춘 엉뚱한
  칸이 캐시·추적에 남았고, 팔이 돌아온 뒤 맞는 칸을 '겹치지 않는다'며 버렸다 (모드 1→2 로도 풀리지 않음).
  → 상주 서버(fr5_server)로 실제 TCP 를 읽어, 팔이 그 자세에 멈춰 있을 때만 칸을 맞추고, 떠나거나 돌아오면 처음부터 다시 맞춘다.

  - 서버가 꺼져 있으면 켜지 않는다 (라이브 화면이 로봇 접속을 만들지 않는다). 그때는 '모름'(off) → 예전처럼 가정한 자세로 맞춘다.
  - 서버가 다른 명령(이동 등)을 실행하는 중이면 그 명령이 끝날 때까지 답이 없다 → READ_TIMEOUT_S 안에 답이 없으면 '움직이는 중'.
  - 읽기 요청에는 GLR_NO_RUNLOG=1 을 붙여 키팅 실행 기록(runs/<실행>/fr5_log)에 쌓이지 않게 한다.
"""
from __future__ import annotations

import re
import socket
import threading
import time

import fr5_client

POLL_S = 0.5            # 자세 읽는 간격
READ_TIMEOUT_S = 0.4    # 이 안에 답이 없으면 서버가 다른 명령(이동)을 하는 중으로 본다 (자세 읽기 자체는 약 0.005 초)
AT_MM = 3.0             # 가정한 자세와 위치 차이가 이 안이고
AT_DEG = 1.5            # 자세(rx, ry, rz) 차이가 이 안이면 '그 자세에 있음'
STILL_MM = 0.5          # 직전 읽기와 이 안이면 '멈춰 있음'
BUSY_WAIT_S = 2.0       # 답이 늦었으면 이만큼 쉬고 다시 묻는다: 늦은 요청은 서버에 줄을 서 있다가 이동이 끝난 뒤 처리되므로, 자주 물으면 키팅 명령 앞에 쌓인다

_XYZ = re.compile(r"TCP 위치 \[mm\]: x (\S+), y (\S+), z (\S+)")
_RPY = re.compile(r"TCP 자세 \[deg\]: rx (\S+), ry (\S+), rz (\S+)")


def parse_show(text: str):
    """pose_tool show 출력 → ([x, y, z], [rx, ry, rz]). 못 읽으면 None."""
    a, b = _XYZ.search(text), _RPY.search(text)
    if not a or not b:
        return None
    try:
        return [float(v.rstrip(",")) for v in a.groups()], [float(v.rstrip(",")) for v in b.groups()]
    except ValueError:
        return None


def read_tcp(timeout: float = READ_TIMEOUT_S):
    """지금 TCP. 서버가 꺼져 있으면 "off", 답이 늦으면(다른 명령 실행 중) "busy", 읽지 못하면 "error"."""
    sock = fr5_client.server_socket()
    if sock is None:
        return "off"
    try:
        r = fr5_client._send(sock, ["pose_tool", "show"], {"GLR_NO_RUNLOG": "1"}, timeout)
    except socket.timeout:
        return "busy"
    except OSError:
        return "error"
    if r.returncode != 0:
        return "error"
    return parse_show(r.stdout) or "error"


def _ang(a: float, b: float) -> float:
    return abs((a - b + 180.0) % 360.0 - 180.0)


def near(tcp, target, mm: float = AT_MM, deg: float = AT_DEG) -> bool:
    (x, r), (tx, tr) = tcp, target
    return sum((p - q) ** 2 for p, q in zip(x, tx)) ** 0.5 <= mm and all(_ang(p, q) <= deg for p, q in zip(r, tr))


class ArmWatch(threading.Thread):
    """POLL_S 마다 TCP 를 읽어 상태를 정한다.
    state: "at" (가정한 자세에 멈춰 있음) / "moving" (움직이는 중이거나 서버가 다른 명령 중) / "away" (다른 자세에 멈춰 있음)
           / "off" (서버 꺼짐 또는 목표 없음: 모름). changes 는 "at" 과 그 밖 사이를 오갈 때마다 1 씩 커진다."""

    def __init__(self, reader=read_tcp, poll_s: float = POLL_S):
        super().__init__(daemon=True)
        self._reader, self._poll = reader, poll_s
        self._lock = threading.Lock()
        self._target = None
        self._last = None
        self.state, self.tcp, self.changes = "off", None, 0
        self._busy = False
        self._stop = threading.Event()

    def set_target(self, target) -> None:
        """칸을 계산하는 자세 ([x,y,z], [rx,ry,rz]). None 이면 보지 않는다 (상태 off)."""
        with self._lock:
            self._target = target
            self._set("off" if target is None else self.state)

    def _set(self, state: str) -> None:
        if (state == "at") != (self.state == "at"):
            self.changes += 1
        self.state = state

    def step(self) -> str:
        """한 번 읽고 상태를 정한다 (시험에서 직접 부른다)."""
        r = self._reader()
        self._busy = r == "busy"
        with self._lock:
            if self._target is None or r == "off":
                self._last = None
                self._set("off")
            elif isinstance(r, str):                 # busy / error: 이동 명령을 실행하는 중일 수 있다 → 맞추지 않는다
                self._last = None
                self._set("moving")
            else:
                still = self._last is not None and near(r, self._last, STILL_MM, 0.2)
                self._last, self.tcp = r, r
                self._set("at" if near(r, self._target) and still else "moving" if not still else "away")
            return self.state

    def run(self) -> None:
        while not self._stop.is_set():
            t0 = time.monotonic()
            self.step()
            wait = BUSY_WAIT_S if self._busy else self._poll
            self._stop.wait(max(0.0, wait - (time.monotonic() - t0)))

    def stop(self) -> None:
        self._stop.set()

    def note(self, pose_name: str) -> str:
        """칸을 맞추지 않을 때 화면에 보일 이유."""
        return {"moving": "팔 움직이는 중: 칸 인식 멈춤",
                "away": f"팔이 {pose_name} 에 없음: 칸 인식 멈춤"}.get(self.state, "")
