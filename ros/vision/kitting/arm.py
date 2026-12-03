"""키팅 Python 코드가 FR5 C++ 도구를 부르는 단 하나의 창구 (pick_item·run_kitting·orient_check·hover_check 가 같이 쓴다).

여기서 정하는 것
  - Stop: 키팅을 멈추는 예외 하나. code 는 실행 로그의 원인 코드다 (AI 분석이 읽는다).
    (전에는 pick_item.Stop 과 run_kitting.Stop 이 이름만 같은 다른 클래스여서, run_kitting 안에서 부른 read_tcp·hover_check 가
     멈추면 run_kitting 이 잡지 못해 실행 로그가 열린 채 남았다. 2026-12-02)
  - run_tool: 도구 실행 + 연결 실패 재시도 + 실패 원인 분류(UNREACHABLE / MOTION_STOPPED / TOOL_FAILED) + 실행 로그.
  - 재시도 규칙 하나: 움직이기 전에 연결부터 실패했을 때만 CONNECT_TRIES 번, CONNECT_WAIT_S 간격
    (2026-11-29: 연결이 몇 초씩 끊겨 3번·2초로는 모자랐다 — 4번 칸 그리퍼 열기).
  - 자세 읽기(pose_tool show)와 역운동학 확인(nudge_tool to, --confirm-motion 없이 = 움직이지 않음).
"""
from __future__ import annotations

import os
import re
import time

import fr5_client  # 상주 서버가 켜져 있으면 그쪽으로, 아니면 도구를 따로 실행
import runlog

CONNECT_TRIES = 6
CONNECT_WAIT_S = 3.0
READ_WAIT_S = 1.0             # 읽기(show·역운동학 확인)가 출력을 못 냈을 때 다시 시도하는 간격
SHOW_LINES = ("[이동]", "[오류]", "[실패]", "도착", "그리퍼 위치", "집기 성공")


class Stop(Exception):
    """키팅 멈춤. code 는 실행 로그의 원인 코드."""

    def __init__(self, msg: str, code: str = "PICK_STOPPED"):
        super().__init__(msg)
        self.code = code


def ik_refused(out: str) -> bool:
    """도구가 역운동학 해가 없어 움직이지 않고 거절했는지. 정확한 거절 문구만 본다
    (nudge_tool 은 성공할 때도 "역운동학 해: 있음" 을 찍으므로 "역운동학 해" 만 보면 비상정지 같은 실패도 여기에 걸린다).
    motion_controller: "목표 위치에 역운동학 해가 없습니다 ... 움직이지 않았습니다"
    tray_pick_tool:    "목표 위에 수직 자세로 닿지 않습니다 (역운동학 해 없음). 움직이지 않았습니다." """
    return ("역운동학 해가 없습니다" in out or "역운동학 해 없음" in out) and "움직이지 않았습니다" in out


def motion_stopped(out: str) -> bool:
    """이동이 끝나기 전에 멈췄는지 (SDK MoveJ/MoveL 반환 185·186). 2026-11-28·29 에는 모두 사람이 비상정지를 누른 경우였다."""
    return re.search(r"반환 코드 18[56]\b", out) is not None


def _connect_failed(code: int, out: str) -> bool:
    """움직이기 전에 연결부터 실패했다 (다시 시도해도 안전하다)."""
    return code != 0 and "로봇 연결 실패" in out and "[이동]" not in out


def run_tool(args: list[str], what: str, step: str | None = None, slot: int | None = None, confirm: bool = True) -> str:
    """C++ 도구 실행. args[0] = 도구 이름. 실패하면 Stop. 출력 전체를 돌려준다.
    step·slot 은 실행 로그의 단계 이름·칸 번호 (도구가 GLR_STEP·GLR_SLOT 으로 받아 이동·그리퍼 기록에 붙인다).
    confirm=False 면 --confirm-motion 을 붙이지 않는다 (이동 도구는 계획만 하고 움직이지 않는다)."""
    full = list(args) + (["--confirm-motion"] if confirm else [])
    print(f"  $ {' '.join(full)}")
    env = runlog.env(step, slot=slot)
    for attempt in range(CONNECT_TRIES):
        r = fr5_client.run(full, env=env)
        out = r.stdout + r.stderr
        if _connect_failed(r.returncode, out) and attempt < CONNECT_TRIES - 1:
            print(f"    (연결 실패, {CONNECT_WAIT_S:.0f} 초 뒤 다시 시도 {attempt + 1}/{CONNECT_TRIES - 1})")
            runlog.event(step or "move", result="retry", cause_code="CONNECT_FAIL", slot=slot,
                         detail={"cmd": args[0], "what": what, "attempt": attempt + 1})
            time.sleep(CONNECT_WAIT_S)
            continue
        break
    for line in out.splitlines():
        if any(s in line for s in SHOW_LINES):
            print("    " + line)
    if r.returncode != 0:
        # 도구가 스스로 거절한 경우(역운동학 해 없음 등)는 C++ 이동 기록에 남지 않으므로 여기서 남긴다.
        errors = [ln.strip() for ln in out.splitlines() if "[오류]" in ln or "[실패]" in ln][-5:]
        # 이동 도구는 움직이기 전에 역운동학을 확인하고 닿지 않으면 움직이지 않고 거절한다 → UNREACHABLE.
        # (그래서 미리 reachable 로 확인하지 않는다. 확인 한 번이 FR5 접속 약 4 초. 2026-11-29)
        code = ("UNREACHABLE" if ik_refused(out) else "MOTION_STOPPED" if motion_stopped(out)
                else "CONNECT_FAIL" if "FR5_SERVER_DOWN" in out          # 서버를 못 켜서 실행하지 않음 (2026-12-03)
                else "FR5_BUSY" if "FR5_BUSY" in out                     # 서버가 접속을 다른 도구(skewer_tool 등)에 빌려준 중
                else "TOOL_FAILED")
        runlog.event(step or "move", result="fail", cause_code=code, slot=slot,
                     detail={"cmd": " ".join(args), "what": what, "exit_code": r.returncode, "errors": errors,
                             "moved": code not in ("UNREACHABLE", "CONNECT_FAIL", "FR5_BUSY")})
        raise Stop(f"{what} 실패 (종료 코드 {r.returncode})" + (": 닿지 않음 (움직이지 않음)" if code == "UNREACHABLE" else ""),
                   code)
    return out


def work_vel_args() -> list[str]:
    """재료를 잡고 놓는 이동에만 쓰는 속도 [%] (FR5_WORK_VEL). 비우면 도구 기본값(FR5_MOTION_VEL)."""
    vel = os.environ.get("FR5_WORK_VEL", "").strip()
    return [f"--vel={vel}"] if vel else []


def _show(patterns: tuple[str, ...], tries: int, what: str) -> list[list[float]]:
    """pose_tool show 출력에서 patterns 를 모두 찾을 때까지 다시 읽는다. 패턴마다 숫자 목록."""
    for _ in range(tries):
        out = fr5_client.run(["pose_tool", "show"]).stdout
        found = [re.search(p, out) for p in patterns]
        if all(found):
            return [[float(v) for v in m.groups()] for m in found]
        time.sleep(READ_WAIT_S)
    raise Stop(f"{what} 를 읽지 못했습니다 (pose_tool show). FR5 연결과 .env 를 확인하세요.", "RPC_READ_FAIL")


def read_tcp(tries: int = 3) -> tuple[list[float], list[float]]:
    """(TCP xyz [mm], rx ry rz [deg]). FR5 연결이 가끔 끊긴다 (2026-11-26: RPC=-2) → 1 초 간격으로 다시."""
    xyz, rpy = _show((r"TCP 위치 \[mm\]: x (\S+), y (\S+), z (\S+)", r"TCP 자세 \[deg\]: rx (\S+), ry (\S+), rz (\S+)"),
                     tries, "TCP")
    return xyz, rpy


def read_joints(tries: int = 3) -> list[float]:
    return _show((r"관절 \[deg\]\s*:\s*(\S+)\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)",), tries, "관절 각도")[0]


def reachable_pose(x: float, y: float, z: float, rx: float, ry: float, rz: float, min_z: float = 0.0,
                   tries: int = CONNECT_TRIES) -> bool:
    """(x, y, z, rx, ry, rz) 에 지금 팔 모양으로 역운동학 해가 있는지 (움직이지 않는 계산만). 연결 실패는 다시 시도."""
    args = ["nudge_tool", "to", f"--ax={x:.1f}", f"--ay={y:.1f}", f"--az={z:.1f}", f"--arx={rx:.2f}", f"--ary={ry:.2f}",
            f"--arz={rz:.2f}", f"--min-z={min_z:.0f}", "--max-travel=1000"]
    for _ in range(tries):
        r = fr5_client.run(args)
        text = r.stdout + r.stderr
        if "역운동학 해: 있음" in text:
            return True
        if "역운동학 해: 없음" in text:
            return False
        time.sleep(CONNECT_WAIT_S)
    raise Stop("역운동학 확인 중 FR5 연결 실패", "RPC_READ_FAIL")
