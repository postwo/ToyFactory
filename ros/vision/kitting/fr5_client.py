"""FR5 C++ 도구를 부르는 창구. 접속은 무조건 상주 서버(ros/manipulator/build/fr5_server)로 한다.

왜: 도구를 따로 실행하면 실행마다 FR5 에 새로 접속하는데, SDK 접속이 한 번에 약 4 초 걸린다 (2026-11-29 실측).
서버는 접속을 한 번만 맺고 같은 도구 코드를 그 접속으로 실행한다 (tools/fr5_server.cpp 설명).

2026-12-03 사용자 결정:
  - 서버가 없으면 처음 부를 때 켠다. 켠 프로그램(run_kitting 등)이 끝나도 서버는 남아 접속을 유지한다.
    끊는 것은 명시적으로만:  python3 kitting/fr5_client.py stop   (상태: status, 켜기: start)
    (예전에는 실행마다 켜고 껐는데, 직전 접속이 안 풀려 서버가 못 켜진 실행(12-02 35번 중 4번)은 도구마다 따로 접속하며
     중간에 '로봇 연결 실패' 가 났다.)
  - 서버를 켜지 못하면 도구를 따로 실행하지 않는다 (움직이지 않고 실패: FR5_SERVER_DOWN).
  - 실행 기록은 지금처럼 실행마다 따로 생긴다 (서버가 요청마다 지금 열린 실행 폴더를 찾는다).
서버가 살아 있는지는 서버가 평생 잡는 잠금 파일(<소켓>.lock)로 본다 (긴 동작 중에는 소켓 질의가 동작이 끝날 때까지 기다리므로).
서버에 없는 도구(skewer_tool 등)는 스스로 서버에서 접속을 넘겨받는다 (src/robot_session.cpp). 여기서는 따로 실행만 한다.
FR5_NO_SERVER=1 이면 예전처럼 도구마다 직접 접속한다 (시험·고장 찾기용).
"""
from __future__ import annotations

import fcntl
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


def socket_path() -> str:
    return os.environ.get("FR5_SERVER_SOCK") or default_socket()


def log_path() -> str:
    """서버 출력 기록 (C++ src/server_link.cpp 와 같은 규칙). 서버는 여러 실행에 걸쳐 남으므로 한 파일에 이어 쓴다."""
    return os.environ.get("FR5_SERVER_LOG") or f"/tmp/fr5_server_{os.getuid()}.log"


def disabled() -> bool:
    return os.environ.get("FR5_NO_SERVER") == "1"


def server_alive(sock: str | None = None) -> bool:
    """서버 프로세스가 살아 있는가: 서버가 잡고 있는 잠금 파일을 누가 쥐고 있는가."""
    try:
        fd = os.open(f"{sock or socket_path()}.lock", os.O_RDONLY)
    except OSError:
        return False
    try:
        fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        return False
    except BlockingIOError:
        return True
    finally:
        os.close(fd)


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
    """살아 있는 서버의 소켓 경로. 없으면 None."""
    p = socket_path()
    return p if server_alive(p) and os.path.exists(p) else None


def with_rotate_vel(args: list[str], env: dict) -> list[str]:
    """저장 자세로 가는 관절 이동(pose_tool goto)에만 FR5_ROTATE_VEL [%] 을 쓴다. 비우면 FR5_MOTION_VEL 그대로."""
    vel = str(env.get("FR5_ROTATE_VEL", "")).strip()
    if not vel or list(args[:2]) != ["pose_tool", "goto"] or any(a.startswith("--vel=") for a in args):
        return list(args)
    return [*args, f"--vel={vel}"]


def run(args: list[str], env: dict | None = None, timeout: float | None = None) -> Result:
    """도구 실행. args[0] = 도구 이름 (예: ["nudge_tool", "to", "--ax=..."]). env 는 subprocess 에 줄 환경 전체.
    서버에 있는 도구는 서버로 보낸다 (없으면 켠다. 켜지 못하면 실행하지 않고 실패). 그 밖의 도구는 따로 실행한다."""
    args = with_rotate_vel(args, env if env is not None else dict(os.environ))
    if args[0] in SERVER_TOOLS and not disabled():
        for attempt in range(2):
            ok, why = ensure_server()
            if not ok:
                tag = "" if "FR5_BUSY" in why else " (FR5_SERVER_DOWN)"
                return Result(1, f"[오류] FR5 서버를 켜지 못해 실행하지 않습니다{tag}: {why}. 기록: {log_path()}\n")
            try:
                return _send(socket_path(), args, env if env is not None else dict(os.environ), timeout)
            except OSError as e:      # 그 사이 서버가 끝났다 → 한 번 다시 켠다
                if attempt == 1:
                    return Result(1, f"[오류] FR5 서버에 명령을 보내지 못했습니다 (FR5_SERVER_DOWN): {e}\n")
    r = subprocess.run([str(TOOLS / args[0])] + args[1:], capture_output=True, text=True, cwd=TOOLS.parent, env=env,
                       timeout=timeout)
    return Result(r.returncode, r.stdout, r.stderr)


def ping(sock_path: str, timeout: float = 3.0) -> bool:
    try:
        return _send(sock_path, ["__ping"], {}, timeout).returncode == 0
    except OSError:
        return False


def state(timeout: float = 3.0) -> str:
    """서버 상태 한 줄: off / lent <도구> <pid> / connected / disconnected / busy (명령 실행 중이라 바로 답하지 못함)."""
    sock = socket_path()
    if not server_alive(sock):
        owner = lent_owner()
        return f"lent {owner[1]} {owner[0]}" if owner else "off"
    try:
        r = _send(sock, ["__ping"], {}, timeout)
        return r.stdout.strip() or "connected"
    except socket.timeout:
        return "busy"
    except OSError:
        return "starting"


def lent_owner() -> tuple[int, str] | None:
    """접속을 빌려 간 도구 (pid, 이름). 표시 파일(<소켓>.lent)이 없거나 그 프로세스가 끝났으면 None."""
    try:
        pid_s, _, name = open(f"{socket_path()}.lent").read().strip().partition(" ")
        pid = int(pid_s)
        os.kill(pid, 0)
        return pid, name
    except PermissionError:
        return int(pid_s), name
    except (OSError, ValueError):
        return None


SERVER_START_TRIES = 8


def ensure_server(tries: int = SERVER_START_TRIES) -> tuple[bool, str]:
    """서버가 없으면 켠다 (따로 떨어진 프로세스: 부른 프로그램이 끝나도 남는다). (준비됨, 실패 이유).
    서버는 접속을 한 번만 시도하고 실패하면 끝나므로(같은 프로세스에서 다시 접속하면 SDK 가 멈췄다, 2026-12-03),
    새 프로세스로 몇 번 다시 켠다. 접속을 빌려 간 도구(skewer_tool 등)가 살아 있으면 켜지 않는다 (FR5_BUSY)."""
    sock = socket_path()
    for attempt in range(1, tries + 1):
        if server_alive(sock):
            os.environ["FR5_SERVER_SOCK"] = sock
            return True, ""
        owner = lent_owner()
        if owner:
            return False, f"FR5 접속을 {owner[1]} (pid {owner[0]}) 가 쓰는 중입니다 (FR5_BUSY). 그 도구가 끝난 뒤 다시 하세요"
        if attempt == 1:
            wait_robot_free()
            print(f"  FR5 서버를 켭니다 (접속은 'python3 kitting/fr5_client.py stop' 으로 끊을 때까지 유지, 기록 {log_path()})",
                  flush=True)
        else:
            print(f"  FR5 서버가 접속하지 못함 → 3 초 뒤 다시 켬 ({attempt}/{tries})", flush=True)
            time.sleep(3.0)
        with open(log_path(), "a") as log:
            log.write(f"\n=== {time.strftime('%Y-%m-%d %H:%M:%S')} 켬 ({' '.join(sys.argv[:1])}, pid {os.getpid()}) ===\n")
            log.flush()
            proc = subprocess.Popen([str(TOOLS / "fr5_server"), "--socket", sock], cwd=TOOLS.parent,
                                    env=dict(os.environ, FR5_SERVER_SOCK=sock), stdin=subprocess.DEVNULL, stdout=log,
                                    stderr=subprocess.STDOUT, start_new_session=True)
        t0 = time.monotonic()
        while time.monotonic() - t0 < 15.0:
            if server_alive(sock) and ping(sock):
                os.environ["FR5_SERVER_SOCK"] = sock
                print(f"  FR5 서버 준비됨 ({time.monotonic() - t0:.1f} 초)", flush=True)
                return True, ""
            code = proc.poll()
            if code is not None and not server_alive(sock):
                break      # 1 = 접속 실패, 3 = 다른 서버가 먼저 켜짐(다음 바퀴에 그것을 쓴다), 4 = 빌려 간 도구가 씀
            time.sleep(0.3)
    return False, f"서버가 FR5 에 접속하지 못했습니다 ({tries}번). 웹 화면·다른 PC 가 접속 중인지 확인하세요"


def stop_server(wait_s: float = 30.0) -> bool:
    """접속을 끊고 서버를 끝낸다. 명령을 실행하는 중이면 그 명령이 끝난 뒤 끝난다."""
    sock = socket_path()
    if not server_alive(sock):
        return True
    try:
        _send(sock, ["__quit"], {}, wait_s)
    except OSError:
        pass
    t0 = time.monotonic()
    while time.monotonic() - t0 < 10.0:
        if not server_alive(sock):
            return True
        time.sleep(0.2)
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
    """run_kitting·kitting_skewer 가 쓰는 창구. start 는 서버가 없으면 켜고, stop 은 아무것도 하지 않는다
    (2026-12-03 사용자 결정: 접속은 끊으라고 할 때까지 유지. 끊기는 stop_server / fr5_client.py stop)."""

    def __init__(self, log_path: Path | None = None):   # log_path 는 예전 호출과 맞추려고 받기만 한다 (서버 기록은 log_path())
        self.sock = socket_path()

    def start(self) -> bool:
        if disabled():
            print("  FR5 서버: 쓰지 않음 (FR5_NO_SERVER=1, 도구가 직접 접속)")
            return True
        already = server_alive(self.sock)
        ok, why = ensure_server()
        if ok:
            print(f"  FR5 서버: {'이미 켜져 있는 것을 씁니다' if already else '켰습니다'} ({self.sock}, 상태 {state()})")
        else:
            print(f"  [오류] FR5 서버를 켜지 못했습니다: {why} (기록 {log_path()})", file=sys.stderr)
        return ok

    def stop(self) -> None:
        """접속을 유지한다 (서버를 끄지 않음)."""


def main(argv: list[str]) -> int:
    cmd = argv[1] if len(argv) > 1 else "status"
    if cmd == "status":
        print(f"FR5 서버: {state()}  (소켓 {socket_path()}, 기록 {log_path()})")
        return 0
    if cmd == "start":
        ok, why = ensure_server()
        print(f"FR5 서버: {state()}" if ok else f"[오류] 켜지 못했습니다: {why} (기록 {log_path()})")
        return 0 if ok else 1
    if cmd == "stop":
        ok = stop_server()
        print("FR5 서버를 끝냈습니다 (접속 끊음)" if ok else "[오류] 서버가 끝나지 않았습니다")
        return 0 if ok else 1
    print("사용법: python3 kitting/fr5_client.py status | start | stop  (ros/manipulator/.env 를 불러온 셸)")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
