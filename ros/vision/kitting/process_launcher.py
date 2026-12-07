#!/usr/bin/env python3
"""대시보드의 시작 버튼으로 공정을 실행하는 상주 공정 실행기 (로봇이 움직인다!). --with-skewer 면 키팅 -> LIMO -> 꼬치 -> 복귀, 없으면 키팅 1사이클만.

터미널에서 run_kitting.py 를 매번 띄우지 않아도, 이 실행기를 한 번 켜 두면 대시보드의 [시작] 으로 키팅이 돈다.
  /operator_command 의 START 를 받으면 → run_kitting.py --card --no-wait --confirm-motion
  (카드 읽기 → 이번 꼬치 5개를 키트박스에 넣고 끝. 2사이클은 '꽂기 완료' 토픽이 생기면 붙인다)

지키는 것
  - 키팅이 도는 동안 온 START 는 무시한다 (두 번 실행하지 않는다).
  - 대시보드 비상정지(/emergency_stop, 래치)가 걸려 있는 동안 온 START 는 거절한다 (메인 서버에서 리셋한 뒤 시작).
    도는 중에 비상정지가 걸리면 run_kitting.py 가 스스로 받아 동작을 멈추고 끝낸다 (estop.py).
  - 시작 조건 확인(팔이 시작 자세인지, 카드 인식 노드, 그리퍼)과 정지·재개는 run_kitting.py 가 그대로 한다.
  - 대시보드에 '시작됨'(OPERATOR_START)은 run_kitting.py 가 준비를 마친 뒤에 보낸다. 실행기가 대신 보내지 않는다.
  - 키팅이 멈춰 끝나면(종료 코드 0 이 아님) 실행기가 /state_event 로 RUN_STOPPED 를 보낸다
    ({"code": "RUN_STOPPED", "reason": "<멈춘 이유>", "stop_code": "<원인 코드>"}).
    이유와 원인 코드는 run_kitting.py 가 마지막에 찍는 결과 한 줄(run_result, @@RESULT {...})에서 읽는다.
    대시보드는 대기로 돌아가 이유를 보여 주고, 다시 시작할 수 있다.
  - 사람은 이때도 비상정지 버튼을 들고 옆에 있어야 한다. 대시보드는 원격에서도 열 수 있으므로,
    작업 영역에 사람이 손을 넣고 있을 때는 이 실행기를 끄거나 대시보드를 누르지 않게 알린다.

실행 (ros/vision 에서, run_kitting.py 와 같은 셸 준비):
  source /opt/ros/humble/setup.bash && source ../install/setup.bash && export ROS_DOMAIN_ID=87
  set -a; source ../manipulator/.env; set +a
  (카드 인식 노드도 다른 셸에서 먼저: ROS_DOMAIN_ID=87 ros2 launch glr_bringup kitting_perception.launch.py)
  PYTHONNOUSERSITE=1 python3 kitting/process_launcher.py                # 실제로 움직인다
  PYTHONNOUSERSITE=1 python3 kitting/process_launcher.py --with-skewer  # 시작 버튼 -> 키팅 -> LIMO -> 꼬치 -> 복귀 (메인 서버·LIMO 필요)
  PYTHONNOUSERSITE=1 python3 kitting/process_launcher.py --plan-only    # 버튼 → 실행 연결만 시험 (계획만, 움직이지 않음)
  run_kitting.py 에 더 넘길 옵션은 -- 뒤에: process_launcher.py -- --immediate-pause
끄기: Ctrl+C. 키팅이 도는 중이면 키팅에 멈춤 신호(SIGINT)를 보내고, 키팅이 정리(실행 로그 aborted, FR5 서버 끄기)를
      마칠 때까지 최대 STOP_WAIT_S 초 출력을 보여 준 뒤 대시보드에 RUN_STOPPED 를 보내고 끈다.
      움직이던 동작은 끝까지 갈 수 있으니 급하면 비상정지를 쓰세요.
기록: results/kitting/launcher/<시각>.log (실행마다 run_kitting.py 출력 전체)

실행기가 꺼져도 키팅이 엉뚱하게 죽지 않게 (2026-12-02)
  - run_kitting.py 는 새 세션으로 띄운다: 터미널의 Ctrl+C·창 닫기는 실행기만 받고, 실행기가 순서대로 멈춘다.
  - 출력은 파이프가 아니라 기록 파일로 바로 쓴다. 실행기는 그 파일을 따라 읽어 화면에 보여 준다.
    (파이프였을 때는 실행기가 죽으면 키팅이 다음 print 에서 BrokenPipeError 로 동작 중간에 죽었다)
  - 실행기가 어떻게 끝나든(강제 종료 포함) 키팅은 SIGINT 를 받아(PR_SET_PDEATHSIG) Ctrl+C 와 같은 정리 길로 끝난다.
    지켜보는 실행기 없이 키팅만 혼자 계속 돌지 않는다.
"""
from __future__ import annotations

import argparse
import ctypes
import json
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Callable, Optional, Protocol

HERE = Path(__file__).resolve().parent
VISION = HERE.parent
sys.path.insert(0, str(HERE))
import run_result as RR  # noqa: E402
COMMAND_TOPIC = "/operator_command"
STATE_TOPIC = "/state_event"
ESTOP_TOPIC = "/emergency_stop"   # 메인 서버가 발행 (래치). 받는 쪽 처리는 estop.py
DEFAULT_DOMAIN = 1            # 대시보드(rosbridge)가 보는 도메인. 환경 변수 GLR_STATE_DOMAIN 으로 바꾼다 (state_event.py 와 같음)
CYCLE1_ARGS = ["--card", "--no-wait"]
GOTO_KITBOX = "GOTO_KITBOX"  # [임시] 팔을 scan_workbox_r 로 (goto_kitbox.py)
GOTO_SCAN_KITBOX = "GOTO_SCAN_KITBOX"  # 대시보드 머리줄 버튼: 팔을 scan_kitbox_r 로 (goto_kitbox.py --to kitbox)
GOTO = {GOTO_KITBOX: ("작업박스", []), GOTO_SCAN_KITBOX: ("키트박스", ["--to", "kitbox"])}   # 명령: (이름, 넘길 옵션)
RESUME_RUN = "RESUME_RUN"  # 대시보드 머리줄 [재개]: 멈춘 키팅을 남은 재료부터 (일시정지의 RESUME 과 다르다)
STOP_WAIT_S = 60.0            # 실행기를 끌 때 키팅이 정리를 마치기를 기다리는 최대 시간
TAIL_POLL_S = 0.1
PR_SET_PDEATHSIG = 1          # linux/prctl.h


class Child(Protocol):
    def poll(self) -> Optional[int]: ...

    def interrupt(self) -> None: ...

    @property
    def result(self) -> Optional[dict]: ...


Spawn = Callable[[list[str]], Child]


def stop_event(code: int, result: Optional[dict]) -> dict:
    """키팅이 멈춰 끝났을 때 대시보드로 보낼 사건. run_kitting.py 의 결과 한 줄(run_result)을 읽는다."""
    if code == 130:
        return {"code": "RUN_STOPPED", "reason": "사람이 Ctrl+C 로 중단", "stop_code": "INTERRUPTED"}
    if not result or result.get("ok"):
        return {"code": "RUN_STOPPED", "reason": f"키팅이 멈췄습니다 (종료 코드 {code}). 실행기 기록을 확인하세요.",
                "stop_code": "RUN_FAILED"}
    return {"code": "RUN_STOPPED", "reason": str(result.get("reason") or "이유 없음").strip().rstrip("."),
            "stop_code": str(result.get("code") or "RUN_FAILED")}


class ProcessLauncher:
    """명령 한 줄씩 받아 키팅을 띄운다. ROS·프로세스는 밖에서 넣어 시험할 수 있게 한다."""

    def __init__(self, spawn: Spawn, extra: list[str], confirm: bool, say: Callable[[str], None] = print,
                 notify: Callable[[dict], None] = lambda event: None, with_skewer: bool = False):
        self._spawn = spawn
        self._notify = notify
        self._extra = extra
        self._confirm = confirm
        self._with_skewer = with_skewer
        self._say = say
        self._child: Optional[Child] = None
        self.estop = False

    def set_estop(self, value: bool) -> None:
        if value != self.estop:
            self._say(f"[실행기] 대시보드 비상정지 {'걸림 — 시작 명령을 받지 않습니다' if value else '해제'}")
        self.estop = value

    def set_notify(self, notify: Callable[[dict], None]) -> None:
        self._notify = notify

    @property
    def busy(self) -> bool:
        if self._child is None:
            return False
        code = self._child.poll()
        if code is None:
            return True
        self._say(f"[실행기] 키팅이 끝났습니다 (종료 코드 {code}{', 정상' if code == 0 else ', 멈춤 — 원인은 위 출력과 실행 기록'}). "
                  "다음 시작을 기다립니다.")
        if code != 0:
            # 대시보드가 '동작 중' 에 남지 않게, 멈춘 이유와 함께 대기로 돌려 보낸다.
            self._notify(stop_event(code, self._child.result))
        self._child = None
        return False

    def _kitting_args(self) -> list[str]:
        """키팅만: run_kitting.py 한 사이클."""
        args = [sys.executable, str(HERE / "run_kitting.py"), *CYCLE1_ARGS, *self._extra]
        return args + ["--confirm-motion"] if self._confirm else args

    def _pipeline_args(self) -> list[str]:
        """키팅 -> LIMO -> 꼬치 -> 복귀: kitting_skewer.py 가 run_kitting.py 를 부른다."""
        return [sys.executable, str(HERE / "kitting_skewer.py"), *([] if self._confirm else ["--plan-only"]), *self._extra]

    def _resume_args(self) -> list[str]:
        if self._with_skewer:
            return [*self._pipeline_args(), "--resume"]
        args = [sys.executable, str(HERE / "run_kitting.py"), "--continue", *self._extra]
        return args + ["--confirm-motion"] if self._confirm else args

    def command(self, text: str) -> None:
        text = text.strip()
        if text not in ("START", RESUME_RUN) and text not in GOTO:
            return               # 정지·재개는 도는 중인 run_kitting.py 가 직접 받는다
        if self.busy:
            self._say("[실행기] 키팅이 이미 도는 중이라 시작 명령을 무시합니다.")
            return
        if self.estop:
            self._say("[실행기] 대시보드 비상정지가 걸려 있어 시작하지 않습니다. 메인 서버에서 리셋한 뒤 다시 누르세요.")
            self._notify({"code": "RUN_STOPPED", "reason": "비상정지가 걸려 있어 시작하지 않음 (리셋 후 다시 시작)",
                          "stop_code": "ESTOP_ACTIVE"})
            return
        if text in GOTO:
            args = [sys.executable, str(HERE / "goto_kitbox.py"), *GOTO[text][1], *(["--confirm-motion"] if self._confirm else [])]
        elif text == RESUME_RUN:
            args = self._resume_args()
        else:
            args = self._pipeline_args() if self._with_skewer else self._kitting_args()
        name = {"START": "시작", RESUME_RUN: "재개"}.get(text) or GOTO[text][0] + " 자세 이동"
        self._say(f"[실행기] {name} 명령을 받았습니다 → {' '.join(args[1:])}")
        self._child = self._spawn(args)

    def shutdown(self, wait_s: float = STOP_WAIT_S, sleep: Callable[[float], None] = time.sleep,
                 clock: Callable[[], float] = time.monotonic) -> None:
        """실행기를 끌 때: 도는 키팅에 멈춤 신호를 보내고 정리가 끝나기를 기다린 뒤, 대시보드에 멈춤을 알린다."""
        if self._child is None or self._child.poll() is not None:
            self.busy
            return
        self._say(f"[실행기] 키팅에 멈춤 신호를 보내고 정리를 기다립니다 (최대 {wait_s:.0f} 초). "
                  "움직이던 동작은 끝까지 갈 수 있으니 급하면 비상정지를 쓰세요.")
        self._child.interrupt()
        end = clock() + wait_s
        while self._child.poll() is None and clock() < end:
            sleep(0.2)
        if self._child.poll() is None:
            self._say("[실행기] 키팅이 아직 끝나지 않았습니다. 실행기가 꺼지면 키팅도 멈춤 신호를 한 번 더 받습니다.")
            self._notify({"code": "RUN_STOPPED", "reason": "실행기를 꺼서 중단", "stop_code": "INTERRUPTED"})
            return
        self.busy           # 끝난 이유를 대시보드에 알린다 (Ctrl+C 로 멈추면 INTERRUPTED)


class LoggedChild:
    """띄운 run_kitting.py. 기록 파일을 따라 읽어 화면에 보여 주고, 마지막 결과 줄(run_result)을 기억한다."""

    def __init__(self, process: subprocess.Popen):
        self.process = process
        self.result: Optional[dict] = None
        self.done = threading.Event()

    def poll(self) -> Optional[int]:
        code = self.process.poll()
        # 출력을 다 읽기 전에는 끝난 것으로 보지 않는다 (결과 줄을 놓치지 않게).
        return code if code is None or self.done.is_set() else None

    def interrupt(self) -> None:
        """run_kitting.py 에만 SIGINT (Ctrl+C 와 같은 정리 길). 하위 스크립트에는 run_kitting 이 넘긴다."""
        if self.process.poll() is None:
            self.process.send_signal(signal.SIGINT)


def _die_with_launcher() -> None:
    """(자식 프로세스에서, exec 전에) 실행기가 죽으면 SIGINT 를 받게 한다. 리눅스 전용, 실패해도 띄우기는 계속한다."""
    try:
        ctypes.CDLL("libc.so.6", use_errno=True).prctl(PR_SET_PDEATHSIG, int(signal.SIGINT))
    except (OSError, AttributeError):
        pass


def tail(path: Path, finished: Callable[[], bool], on_line: Callable[[str], None],
         sleep: Callable[[float], None] = time.sleep) -> None:
    """기록 파일을 따라 읽는다. 줄이 끝나야(\n) 넘기고, finished() 가 참이 된 뒤 남은 것을 모두 넘기고 끝낸다."""
    pending = ""
    with path.open(encoding="utf-8", errors="replace") as f:
        while True:
            piece = f.readline()
            if piece:
                pending += piece
                if pending.endswith("\n"):
                    on_line(pending)
                    pending = ""
                continue
            if finished():
                rest = pending + f.read()
                for line in rest.splitlines(keepends=True):
                    on_line(line if line.endswith("\n") else line + "\n")
                return
            sleep(TAIL_POLL_S)


def spawn_logged(logdir: Path) -> Spawn:
    """run_kitting.py 를 ros/vision 에서 새 세션으로 띄운다. 출력은 기록 파일로 바로 쓰고, 실행기는 따라 읽어 화면에 보여 준다."""
    def spawn(args: list[str]) -> Child:
        logdir.mkdir(parents=True, exist_ok=True)
        path = logdir / time.strftime("%Y%m%d_%H%M%S.log")
        # 파일로 받아도 파이썬 출력이 쌓였다가 늦게 나온다. 진행이 바로 보이게 버퍼를 끈다.
        env = dict(os.environ, PYTHONUNBUFFERED="1")
        with path.open("w", encoding="utf-8") as out:
            process = subprocess.Popen(args, cwd=VISION, stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                       env=env, start_new_session=True, preexec_fn=_die_with_launcher)
        child = LoggedChild(process)

        def on_line(line: str) -> None:
            print(line, end="", flush=True)
            found = RR.parse(line)     # 들여 쓴 하위 스크립트의 결과 줄은 읽지 않는다
            if found is not None:
                child.result = found

        def pump() -> None:
            try:
                tail(path, lambda: process.poll() is not None, on_line)
            finally:
                child.done.set()
        threading.Thread(target=pump, daemon=True).start()
        print(f"[실행기] 기록: {path}")
        return child
    return spawn


def run_ros(launcher: ProcessLauncher) -> None:
    import rclpy
    from rclpy.context import Context
    from rclpy.executors import SingleThreadedExecutor
    from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
    from std_msgs.msg import Bool, String

    context = Context()
    rclpy.init(context=context, domain_id=int(os.environ.get("GLR_STATE_DOMAIN", DEFAULT_DOMAIN)))
    node = rclpy.create_node("process_launcher", context=context)
    events = node.create_publisher(String, STATE_TOPIC, 10)
    launcher.set_notify(lambda event: events.publish(String(data=json.dumps(event, ensure_ascii=False))))
    node.create_subscription(String, COMMAND_TOPIC, lambda m: launcher.command(m.data), 10)
    latched = QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.TRANSIENT_LOCAL)
    node.create_subscription(Bool, ESTOP_TOPIC, lambda m: launcher.set_estop(bool(m.data)), latched)
    executor = SingleThreadedExecutor(context=context)
    executor.add_node(node)
    print(f"[실행기] 대시보드의 시작 버튼을 기다립니다 ({COMMAND_TOPIC}, 도메인 {os.environ.get('GLR_STATE_DOMAIN', DEFAULT_DOMAIN)}). "
          "끄려면 Ctrl+C.")
    try:
        while True:
            executor.spin_once(timeout_sec=0.5)
            launcher.busy       # 끝난 키팅을 알리고 다음 시작을 받을 수 있게 한다
    except KeyboardInterrupt:
        # Humble 의 rclpy 는 Ctrl+C 뒤에도 컨텍스트를 살려 두므로 (2026-12-02 확인) 키팅을 정리한 뒤 RUN_STOPPED 를 보낼 수 있다
        launcher.shutdown()
        time.sleep(0.5)         # 마지막 사건이 나갈 시간
        raise
    finally:
        node.destroy_node()
        context.try_shutdown()


def main(argv: Optional[list[str]] = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    extra = argv[argv.index("--") + 1:] if "--" in argv else []
    own = argv[:argv.index("--")] if "--" in argv else argv
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--plan-only", action="store_true", help="시작 버튼을 받으면 계획만 출력한다 (로봇이 움직이지 않음)")
    ap.add_argument("--with-skewer", action="store_true",
                    help="키팅 뒤에 LIMO 로 이동해 꼬치 1개를 꽂고 복귀한다 (kitting_skewer.py, 패킹·뚜껑 열기 생략)")
    a = ap.parse_args(own)
    for bad in ("--confirm-motion", "--card", "--no-wait", "--cycle2", "--wait-start"):
        if bad in extra:
            ap.error(f"{bad} 는 실행기가 정합니다. -- 뒤에 넣지 마세요.")
    try:
        # 카드 인식(glr_interfaces)은 키팅이 팔을 card 자세까지 옮긴 뒤에 쓴다. 빠져 있으면 켜지 않는다.
        import glr_interfaces.msg  # noqa: F401
    except ImportError as e:
        print(f"[실행기] glr_interfaces 를 불러오지 못해 켜지 않습니다 ({e}).\n"
              "         ros/vision 에서: source /opt/ros/humble/setup.bash && source ../install/setup.bash", file=sys.stderr)
        return 2
    sys.path.insert(0, str(VISION))
    from settings import VisionSettings  # noqa: E402  기록 폴더를 run_kitting.py 의 results/kitting 과 맞춘다
    logdir = VisionSettings.from_env().results_dir / "kitting" / "launcher"
    launcher = ProcessLauncher(spawn_logged(logdir), extra, confirm=not a.plan_only, with_skewer=a.with_skewer)
    if a.plan_only:
        print("[실행기] 계획만 모드: 시작 버튼을 받아도 로봇은 움직이지 않습니다.")
    try:
        run_ros(launcher)
    except KeyboardInterrupt:
        print("\n[실행기] 끕니다.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
