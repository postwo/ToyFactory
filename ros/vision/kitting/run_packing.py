#!/usr/bin/env python3
"""패킹 하강(packing_tool descend)을 그대로 실행하면서 대시보드에 진행을 알린다 (로봇이 움직인다!).

옵션은 바꾸지 않고 packing_tool 에 넘긴다. 안전 장치와 멈춤 판단은 모두 packing_tool 의 것이다.
  --confirm-motion 이 있을 때만 알린다.
  시작           → PACKING
  밀림으로 정지  → PACK_CHECK_FAIL ([정지] 줄이 나온 경우만. 연결·카메라 오류는 검사 실패가 아니다)
안착 높이에 닿았다고 합격(PACK_OK)은 아니다. 틈·기울기를 확인한 사람이 보낸다:
  python3 kitting/state_event.py PACK_OK --gap-mm 3.2 --tilt-deg 1.1

실행 (ros/vision 에서, manipulator/.env 를 불러온 셸):
  python3 kitting/run_packing.py --vel=5 --confirm-motion
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Callable, Iterable

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import state_event as SE  # noqa: E402

MANIPULATOR = HERE.parents[1] / "manipulator"
STOPPED = "[정지]"            # packing_tool 이 밀림·걸림으로 멈출 때의 출력


def launch(command: list[str]) -> tuple[Iterable[str], Callable[[], int]]:
    """도구를 manipulator 폴더에서 실행하고 (출력 줄, 끝나기를 기다리는 함수)를 돌려준다."""
    process = subprocess.Popen(command, cwd=MANIPULATOR, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               text=True, encoding="utf-8", errors="replace")
    return process.stdout, process.wait


def run(args: list[str], runner=launch, opener=SE._open_ros) -> int:
    command = [str(MANIPULATOR / "build" / "packing_tool"), "descend", *args]
    moving = "--confirm-motion" in args
    if moving:
        SE.start(opener)
        SE.emit("PACKING")
    try:
        lines, wait = runner(command)
        stopped = False
        for line in lines:
            print(line, end="", flush=True)
            stopped = stopped or line.startswith(STOPPED)
        code = wait()
        if stopped:
            SE.emit("PACK_CHECK_FAIL")
        return code
    finally:
        SE.stop()


if __name__ == "__main__":
    sys.exit(run(sys.argv[1:]))
