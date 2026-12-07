"""FR5 조작 창구. 로봇 통신은 C++ 도구가 하고, 여기서는 kitting/fr5_client 로 부르고 출력을 읽는다."""
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "kitting"))

import fr5_client  # noqa: E402
import motion_guard as MG  # noqa: E402

HOLDING = 2  # 그리퍼 동작 상태: 물체 잡음
MAX_TRAVEL_MM = 550  # 키트박스 끝 칸에서 1번 꼬챙이까지 직선 약 480 mm (nudge_tool 기본 한도 450)


class RobotStop(RuntimeError):
    """더 진행하면 안 되는 상태. 그 자리에서 멈춘다(그리퍼를 열지 않는다)."""


@dataclass(frozen=True)
class Status:
    xyz: tuple
    auto: bool
    fault: str


def parse_status(text: str) -> Status:
    where = re.search(r"TCP 위치 \[mm\]: x (-?[\d.]+), y (-?[\d.]+), z (-?[\d.]+)", text)
    state = re.search(r"모드 (자동|수동).*?고장 코드 (\d+/\d+)", text)
    if not where or not state:
        raise RobotStop("로봇 상태를 읽지 못했습니다:\n" + text)
    return Status(tuple(float(v) for v in where.groups()), state.group(1) == "자동", state.group(2))


def parse_gripper(text: str):
    """(동작 상태, 열림 %)."""
    state = re.search(r"동작 완료 상태\s*:\s*오류 \d+, 상태 (\d+)", text)
    position = re.search(r"현재 위치 \[%\]\s*:\s*(\d+)", text)
    if not state or not position:
        raise RobotStop("그리퍼 상태를 읽지 못했습니다:\n" + text)
    return int(state.group(1)), int(position.group(1))


class Robot:
    def __init__(self, run=fr5_client.run) -> None:
        self._run = run

    def _tool(self, *args: str, timeout: float = 180.0) -> str:
        if "--confirm-motion" in args:       # 팔·그리퍼를 움직이는 명령: 일시정지면 기다리고 정지면 보내지 않는다
            try:
                MG.gate()
            except MG.Stopped as e:
                raise RobotStop(str(e))
            if MG.active():                  # 이동 중에 일시정지하면 도구가 재개까지 돌아오지 않는다
                timeout = None
        result = self._run(list(args), timeout=timeout)
        if result.returncode != 0:
            raise RobotStop(f"{args[0]} 실패:\n{result.stdout}{result.stderr}")
        return result.stdout

    def status(self) -> Status:
        return parse_status(self._tool("pose_tool", "show"))

    def check(self) -> Status:
        status = self.status()
        if not status.auto or status.fault != "0/0":
            raise RobotStop(f"자동 모드가 아니거나 고장입니다 (자동={status.auto}, 고장 {status.fault})")
        return status

    def gripper(self):
        return parse_gripper(self._tool("gripper_tool", "info"))

    def ensure_gripper(self) -> None:
        """빈손인데 그리퍼가 꺼져 있으면 켠다 (키팅의 gripper_ready_empty_hand 와 같은 일). 단독·9단계 실행은 키팅이 켜 주지 않는다."""
        def active(text: str) -> bool:
            found = re.search(r"활성화 상태\s*:\s*오류 \d+, 상태 (\d+)", text)
            return bool(found) and found.group(1) == "1"

        self.check()
        info = self._tool("gripper_tool", "info")
        if active(info) or parse_gripper(info)[0] == HOLDING:
            return
        print("  그리퍼가 꺼져 있어 켭니다")
        self._tool("gripper_tool", "act", "1", "--index=1", "--confirm-motion")
        time.sleep(1.0)
        if not active(self._tool("gripper_tool", "info")):
            raise RobotStop("그리퍼를 켜지 못했습니다")

    def check_holding(self) -> int:
        self.check()
        state, position = self.gripper()
        if state != HOLDING:
            raise RobotStop(f"과일을 잡고 있지 않습니다 (상태 {state}, {position}%)")
        return position

    def move(self, x: float, y: float, z: float, rpy, vel: int) -> None:
        self.check()
        out = self._tool("nudge_tool", "to", f"--ax={x:.2f}", f"--ay={y:.2f}", f"--az={z:.2f}",
                         f"--arx={rpy[0]}", f"--ary={rpy[1]}", f"--arz={rpy[2]}", f"--vel={vel}", f"--max-travel={MAX_TRAVEL_MM}",
                         "--confirm-motion")
        if "TCP 위치" not in out:
            raise RobotStop("이동하지 못했습니다:\n" + out)
        print(f"  이동 x {x:.1f} y {y:.1f} z {z:.1f} ({vel}%)")

    def goto(self, pose: str, vel: int) -> None:
        self.check()
        self._tool("pose_tool", "goto", pose, f"--vel={vel}", "--confirm-motion")
        print(f"  이동 {pose} ({vel}%)")

    def grip(self, percent: int, force: int = 30) -> None:
        self._tool("gripper_tool", "move", str(percent), "--index=1", f"--force={force}", "--confirm-motion")
