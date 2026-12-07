"""fr5_server 의 상태 발행(<명령 소켓>.state)을 받아 최신 값 하나를 들고 있는다 (읽기 전용, ROS 없이 시험한다).

2026-12-03 사용자 결정:
  FR5 접속은 상주 서버(ros/manipulator/tools/fr5_server.cpp) 하나가 계속 쥐므로 브리지는 로봇에 직접 접속하지 않고,
  서버가 따로 도는 스레드로 흘려보내는 실시간 상태를 받는다 (이동 명령 중에도 끊기지 않는다).
  서버가 꺼져 있으면 브리지는 서버를 켜지 않고, 키팅이나 `fr5_client.py start` 가 켤 때까지 기다렸다가 붙는다.
  (트윈이 로봇 접속을 새로 만들지 않는다. 라이브 화면 kitting/arm_watch.py 와 같은 원칙)

한 줄 형식은 ros/manipulator/src/state_stream.hpp 에 있다.
"""
import json
import math
import os
import socket
import threading
import time

JOINT_COUNT = 6


def default_state_socket():
    """fr5_client.socket_path() 와 같은 규칙 + '.state'. 서버와 같은 PC, 같은 사용자여야 한다."""
    command = os.environ.get("FR5_SERVER_SOCK") or f"/tmp/fr5_server_{os.getuid()}.sock"
    return command + ".state"


def parse_line(line):
    """한 줄 → {'t', 'joints_deg', 'gripper_pos', ...}. 형식이 어긋나면 None (그 줄은 버린다)."""
    try:
        data = json.loads(line)
    except (ValueError, TypeError):
        return None
    if not isinstance(data, dict):
        return None
    joints = data.get("joints_deg")
    if not isinstance(joints, list) or len(joints) != JOINT_COUNT:
        return None
    try:
        joints = [float(v) for v in joints]
        t = float(data["t"])
        gripper = float(data["gripper_pos"])
    except (KeyError, TypeError, ValueError):
        return None
    if not all(math.isfinite(v) for v in joints + [t, gripper]):
        return None
    out = dict(data)
    out.update(t=t, joints_deg=joints, gripper_pos=gripper)
    return out


class ServerStateSource:
    """백그라운드 스레드가 상태 소켓에 붙어 줄을 읽는다. 끊기거나 없으면 retry_s 마다 다시 붙는다."""

    def __init__(self, path=None, retry_s=1.0, log=None, clock=time.monotonic):
        self.path = path or default_state_socket()
        self._retry_s = retry_s
        self._log = log
        self._clock = clock
        self._lock = threading.Lock()
        self._latest = None
        self._received = None
        self._stop = threading.Event()
        self._thread = None
        self._sock = None
        self.connected = False

    def start(self):
        self._thread = threading.Thread(target=self._run, name="fr5_state", daemon=True)
        self._thread.start()
        return self

    def stop(self):
        self._stop.set()
        sock = self._sock
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        if self._thread is not None:
            self._thread.join(timeout=2.0)

    def latest(self):
        """(최신 값, 받은 시각(clock)). 받은 적 없으면 (None, None)."""
        with self._lock:
            return self._latest, self._received

    def _say(self, level, text):
        if self._log is None:
            return
        # rclpy 로거는 같은 줄에서 심각도가 바뀌면 ValueError 를 낸다. 심각도마다 부르는 줄을 나눈다.
        # (2026-12-04: "붙었습니다"(info) 뒤 "끊겼습니다"(warn) 에서 수신 스레드가 죽어 서버를 다시 켜도 트윈이 멈춰 있었다)
        if level == "info":
            self._log.info(text)
        else:
            self._log.warn(text)

    def _run(self):
        waiting_logged = False
        while not self._stop.is_set():
            try:
                sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                sock.connect(self.path)
            except OSError:
                sock.close()
                if not waiting_logged:
                    self._say("warn", f"fr5_server 상태 소켓을 기다립니다 ({self.path}). "
                                      "서버는 키팅이나 `fr5_client.py start` 가 켭니다 (브리지는 켜지 않음)")
                    waiting_logged = True
                self._stop.wait(self._retry_s)
                continue
            waiting_logged = False
            self._sock = sock
            self.connected = True
            self._say("info", f"fr5_server 상태 소켓에 붙었습니다: {self.path}")
            try:
                self._read_lines(sock)
            finally:
                self.connected = False
                self._sock = None
                sock.close()
            if not self._stop.is_set():
                self._say("warn", "fr5_server 상태 연결이 끊겼습니다 (서버가 끝났거나 다른 도구가 접속을 빌려 감). 다시 붙습니다")
                self._stop.wait(self._retry_s)

    def _read_lines(self, sock):
        buffer = b""
        while not self._stop.is_set():
            try:
                chunk = sock.recv(65536)
            except OSError:
                return
            if not chunk:
                return
            buffer += chunk
            *lines, buffer = buffer.split(b"\n")
            if len(buffer) > 65536:   # 줄바꿈 없는 긴 데이터: 버린다
                buffer = b""
            for raw in lines:
                sample = parse_line(raw.decode("utf-8", "replace"))
                if sample is not None:
                    with self._lock:
                        self._latest = sample
                        self._received = self._clock()
