"""FR5 C++ 도구를 부르는 창구. 상주 서버(ros/manipulator/build/fr5_server)가 켜져 있으면 그쪽으로 보내고,
없으면 지금까지처럼 도구를 따로 실행한다. 어느 쪽이든 결과(종료 코드, 출력)는 같다.

왜: 도구를 따로 실행하면 실행마다 FR5 에 새로 접속하는데, SDK 접속이 한 번에 약 4 초 걸린다 (2026-11-29 실측).
서버는 접속을 한 번만 맺고 같은 도구 코드를 그 접속으로 실행한다 (tools/fr5_server.cpp 설명).

환경 변수 FR5_SERVER_SOCK 에 소켓 경로가 있고 그 소켓이 열려 있을 때만 서버를 쓴다.
run_kitting.py 가 시작할 때 서버를 켜고 이 변수를 넣으므로, 그 아래에서 부르는 pick_item·orient_check 도 서버를 쓴다.
주의: 로봇은 한 곳에서만 접속할 수 있어, 서버가 켜져 있는 동안 도구를 따로 실행하면 접속에 실패한다.
"""
from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[2] / "manipulator" / "build"
SERVER_TOOLS = ("pose_tool", "nudge_tool", "tray_pick_tool", "gripper_tool")


@dataclass
class Result:
    returncode: int
    stdout: str
    stderr: str = ""


def default_socket() -> str:
    return f"/tmp/fr5_server_{os.getuid()}.sock"


def _send(sock_path: str, args: list[str], env: dict | None, timeout: float | None) -> Result:
    lines = []
    for k, v in (env or {}).items():
        if (k.startswith("GLR_") or k.startswith("FR5_")) and "\n" not in str(v):
            lines.append(f"ENV {k}={v}")
    lines += [f"ARG {a}" for a in args] + ["END", ""]
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(timeout)
        s.connect(sock_path)
        s.sendall("\n".join(lines).encode("utf-8"))
        chunks = []
        while True:
            b = s.recv(65536)
            if not b:
                break
            chunks.append(b)
    text = b"".join(chunks).decode("utf-8", "replace")
    head, _, body = text.partition("\n")
    if not head.startswith("EXIT "):
        return Result(1, f"[오류] 서버 응답을 읽지 못했습니다: {head[:80]}\n")
    return Result(int(head[5:]), body)


def server_socket() -> str | None:
    p = os.environ.get("FR5_SERVER_SOCK")
    return p if p and os.path.exists(p) else None


def run(args: list[str], env: dict | None = None, timeout: float | None = None) -> Result:
    """도구 실행. args[0] = 도구 이름 (예: ["nudge_tool", "to", "--ax=..."]). env 는 subprocess 에 줄 환경 전체."""
    sock = server_socket()
    if sock and args[0] in SERVER_TOOLS:
        return _send(sock, args, env if env is not None else dict(os.environ), timeout)
    r = subprocess.run([str(TOOLS / args[0])] + args[1:], capture_output=True, text=True, cwd=TOOLS.parent, env=env,
                       timeout=timeout)
    return Result(r.returncode, r.stdout, r.stderr)


def ping(sock_path: str, timeout: float = 3.0) -> bool:
    try:
        return _send(sock_path, ["__ping"], {}, timeout).returncode == 0
    except OSError:
        return False


def robot_connections() -> int:
    """이 PC 에서 FR5 컨트롤러(FR5_IP)로 열린 TCP 연결 수. 알 수 없으면 0."""
    ip = os.environ.get("FR5_IP", "")
    if not ip:
        return 0
    try:
        out = subprocess.run(["ss", "-tn", "dst", ip], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return 0
    return sum(1 for ln in out.splitlines()[1:] if ln.strip())


def wait_robot_free(max_wait_s: float = 25.0) -> bool:
    """직전 실행의 FR5 접속이 풀릴 때까지 기다린다 (2026-12-02: 접속이 남은 채 서버를 켜면 '로봇 연결 실패(RPC=-2)' 로 서버가 안 켜졌다).
    시간 안에 안 풀리면 (다른 PC·웹 화면이 잡고 있을 수 있다) 그래도 시도한다."""
    t0 = time.monotonic()
    n = robot_connections()
    if n == 0:
        return True
    print(f"  FR5 접속이 {n}개 남아 있어 풀릴 때까지 기다립니다 (최대 {max_wait_s:.0f} 초)")
    while time.monotonic() - t0 < max_wait_s:
        time.sleep(1.0)
        if robot_connections() == 0:
            print(f"  접속이 풀렸습니다 ({time.monotonic() - t0:.0f} 초)")
            return True
    print("  [주의] 접속이 안 풀렸지만 서버 켜기를 시도합니다 (팀원·웹 화면이 FR5 를 잡고 있는지 확인하세요)", file=sys.stderr)
    return False


class Server:
    """run_kitting 이 쓰는 서버 켜고 끄기. 이미 켜진 서버가 있으면 그것을 쓰고 끄지 않는다."""

    def __init__(self, log_path: Path):
        self.sock = os.environ.get("FR5_SERVER_SOCK") or default_socket()
        self.log_path = log_path
        self.proc = None

    def start(self, wait_s: float = 20.0) -> bool:
        if os.path.exists(self.sock) and ping(self.sock):
            os.environ["FR5_SERVER_SOCK"] = self.sock
            print(f"  FR5 서버: 이미 켜져 있는 것을 씁니다 ({self.sock})")
            return True
        wait_robot_free()
        env = dict(os.environ, FR5_SERVER_SOCK=self.sock)
        self.proc = subprocess.Popen([str(TOOLS / "fr5_server"), "--socket", self.sock], cwd=TOOLS.parent, env=env,
                                     stdout=open(self.log_path, "w"), stderr=subprocess.STDOUT)
        t0 = time.monotonic()
        while time.monotonic() - t0 < wait_s:
            if self.proc.poll() is not None:
                break
            if os.path.exists(self.sock) and ping(self.sock):
                os.environ["FR5_SERVER_SOCK"] = self.sock
                print(f"  FR5 서버 켬 ({time.monotonic() - t0:.1f} 초, 기록 {self.log_path})")
                return True
            time.sleep(0.3)
        print(f"  [주의] FR5 서버를 켜지 못해 도구를 따로 실행합니다 (기록 {self.log_path})", file=sys.stderr)
        self.stop()
        return False

    def stop(self) -> None:
        if self.proc is None:
            return
        try:
            if self.proc.poll() is None:
                try:
                    _send(self.sock, ["__quit"], {}, 5.0)
                except OSError:
                    pass
                self.proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        finally:
            self.proc = None
            os.environ.pop("FR5_SERVER_SOCK", None)
