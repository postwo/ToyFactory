#!/usr/bin/env python3
"""키팅 자동 실행: 작업박스의 재료를 정한 순서대로 집어 LIMO 위 키트박스 1번 칸부터 차례로 넣는다. 사람에게 묻지 않고 이어서 한다.
사람은 옆에서 비상정지 버튼을 들고 지켜본다 (2026-11-29 사용자 결정). 어느 단계든 실패하면 그 자리에서 전체를 멈춘다.

흐름 (기존 도구를 그대로 부르고, 이 파일은 순서와 멈춤 판단만 한다)
  0. 실행 로그 시작 (analysis.fr5_run start kitting)
     시작 자세가 아니면 확인된 길로 돌아온 뒤 시작한다 (2026-12-02 사용자 결정). 그 밖의 자리면 움직이지 않고 멈춘다.
       조립 쪽(J1 < -100°, 가르친 자세와 관절마다 10° 안): via_wall_assemble → via_wall_kitbox → scan_kitbox_r
         (곧바로 가면 손목 카메라가 벽에 닿는다)
       카드 자세 위(카드 읽기 중에 멈춘 자리): 그 방향 그대로 z 200 까지 올림 → scan_workbox_r
  1. 키트박스 칸 찾기: 빈손으로 scan_kitbox_r 에서 한 번 찍어 다섯 칸 위치를 구한다 (place_item 과 같은 kitbox_slots).
     시작할 때 박스는 비어 있다고 본다 (5번 칸은 이 자세에서 그리퍼에 가려 비었는지 모르지만 위치는 박스 모델로 나온다).
     LIMO·박스는 고정되어 있지 않으므로, 재료를 하나 넣고 빈손으로 scan_kitbox_r 에 돌아올 때마다 다시 찍어 칸 위치를 새로 구한다.
     그리퍼가 꺼져 있으면(활성화 0) 여기서 빈손으로 켜고 100 % 연다.
  2. 재료마다 (n 번째 재료 → n 번 칸):
     a. scan_workbox_r 로 가서 그리퍼가 열려 있는지 확인 (열려 있지 않으면 멈춤. 작업박스 위에서는 열지 않는다)
        (꼬치의 첫 재료 앞에서 한 번: /perception/scan_workspace 서비스로 작업박스를 스캔해 /perception/workbox_items 발행 → Unity.
         publish_workbox 노드가 떠 있어야 한다: ros2 launch glr_bringup kitting_perception.launch.py. 실패해도 키팅은 계속)
     b. 집기
        공 모양: pick_item.py <재료> --confirm-motion (scan → 카메라 보정 → hover → 잡고 hover 높이)
        납작한 재료: pick_item.py 계획만으로 위치 → orient_check.py 로 rz 와 rz±90 두 확인 자세를 찍고
                     face_check 로 정면이 민무늬 면인지 본다. 정확히 한 쪽만 민무늬일 때 그 rz 로 잡는다 (아니면 멈춤).
                     (2026-11-29: 앞 테두리 각도만 믿고 정면에 무늬 면이 보이는 채(= 민무늬 면을 잡는 방향) 내려가 사용자가 비상정지 → 면 판단 추가)
                     앞 테두리가 5° 넘게 비뚤면 한 번 다시 → 관찰 높이에서 바로 hover → tray_pick_tool grasp
     c. 옮기기: scan_workbox_r → scan_kitbox_r (2026-11-28 에 확인한 경로)
     d. 놓기: 칸 위 z 150 → 놓는 높이(place_item.place_z) 까지 내림 → 그리퍼 100 % 열기 → z 150 → scan_kitbox_r
  3. 실행 로그 끝 (done, 멈췄으면 fail 과 원인 코드)

카드 모드 (--card): 카드를 읽어 한 사이클을 자동으로 한다 (2026-11-29 사용자 요청)
  0. card 자세 위(z 200) → card 자세로 내려가 카드 인식 노드(glr_card_reader)의 /perception/read_card 를 부르고
     발행된 /perception/card_order (glr_interfaces/CardOrder) 를 읽는다: fruits = 이번 꼬치 5개, other_fruits = 나중 꼬치 5개.
     card 자세는 팔 모양 2번으로 가르쳐 있어, 지금 팔 모양(5번)에서 같은 TCP 로 직선 이동한다. 카드는 사람이 매번 그 자리에 둔다.
  1. 이번 꼬치 5개를 키트박스 1~5번 칸에 넣는다 (위 흐름. 칸 순서는 상관없다: card_orders.json).
  2. scan_kitbox_r 에서 기다린다: LIMO 가 나갔다가 빈 키트박스를 싣고 돌아오면 (칸 찾기가 믿을 만하고 차 있는 칸이 없는 상태가
     몇 번 연속) 나머지 꼬치 5개를 같은 방법으로 넣는다. --no-wait 이면 1 에서 끝내고, 나중에 --cycle2 로 나머지를 한다.
  카드 결과는 results/kitting/card_state.json 에 남긴다.
  인식 노드 (다른 셸에서 먼저 띄운다. 카드 인식 + 작업박스 위치 발행. 메인 서버 없이 쓰는 것이 기본):
    source ros/install/setup.bash && ROS_DOMAIN_ID=87 ros2 launch glr_bringup kitting_perception.launch.py

실행 (ros/vision 에서, manipulator/.env 를 불러온 셸):
  source /opt/ros/humble/setup.bash && export ROS_DOMAIN_ID=87
  set -a; source ../manipulator/.env; set +a
  PYTHONNOUSERSITE=1 python3 kitting/run_kitting.py                       # 계획만: 움직이지 않는다 (팔이 scan_kitbox_r 이면 칸 찾기까지)
  PYTHONNOUSERSITE=1 python3 kitting/run_kitting.py --confirm-motion      # 실제로 한다
  --items blueberry,strawberry,orange,grape,starfruit  (기본값. n 번째 재료 → n 번 칸)
  --items orange,grape,starfruit --start-slot 3        (이어서: 1·2번이 이미 찼을 때)
  --card [--no-wait] [--wait-timeout 1800]             (카드 읽기 → 이번 꼬치 → LIMO 돌아오면 나머지 꼬치)
  --cycle2                                             (card_state.json 의 나머지 꼬치. 빈 박스가 돌아온 뒤)
기록: results/kitting/run_<시각>/ (칸 사진, log.json) + FR5 실행 로그 runs/<실행>/fr5_log/
대시보드 알림: 실제로 움직일 때만 /state_event 를 도메인 1(GLR_STATE_DOMAIN)로 보낸다 (state_event.py).
작업자 명령: 재료 사이에서 대시보드의 정지·재개를 따른다 (operator_gate.py). --wait-start 를 주면 대시보드의
시작 버튼을 받은 뒤에 움직인다 (사람은 이때도 비상정지 버튼을 들고 옆에 있어야 한다).
--immediate-pause 를 주면 팔이 움직이는 중에도 바로 멈추고 이어 간다 (pause_switch.py, C++ 도구를 다시 빌드해야 함).
"""
from __future__ import annotations

import argparse
import _thread
import json
import os
import threading
import re
import signal
import subprocess
import sys
import time
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import cv2  # noqa: E402
import numpy as np  # noqa: E402

import arm  # noqa: E402  (FR5 도구 호출 창구: 실행·재시도·멈춤 예외)
import estop as ES  # noqa: E402  (대시보드 비상정지 → 동작 멈춤)
import face_check as FC  # noqa: E402
import light_profile  # noqa: E402
import hover_check as HC  # noqa: E402
import fr5_client as FR  # noqa: E402
import kitbox_slots as K  # noqa: E402
import kitting_topics as KT  # noqa: E402
import pick_item as P  # noqa: E402
import place_item as PL  # noqa: E402
import run_result as RR  # noqa: E402
import progress as PG  # noqa: E402
import goto_kitbox as GK  # noqa: E402
import runlog  # noqa: E402
import state_event as SE  # noqa: E402
from operator_gate import OperatorGate  # noqa: E402
from pause_switch import PauseSwitch  # noqa: E402
import workbox_scan_client as WS  # noqa: E402
from handeye import HandEye  # noqa: E402
from settings import VisionSettings  # noqa: E402
from taught_poses import TaughtPoses  # noqa: E402

REPO = HERE.parents[2]
DEFAULT_ITEMS = "blueberry,strawberry,orange,grape,starfruit"
WORK_POSE = "scan_workbox_r"
KIT_POSE = "scan_kitbox_r"
START_TOL_MM = 10.0            # 시작할 때 팔이 두 scan 자세 중 하나에 이만큼 안에 있어야 한다
# 조립 쪽(꼬치·LIMO 스캔 자리, J1 < -100°)에서 시작하면 벽을 피해 돌아서 온다 (2026-12-02 사용자 결정).
# 곧바로 scan_kitbox_r 로 가면 손목 카메라가 벽에 닿는다 (2026-11-28). 11-28 에 확인한 경로:
#   via_wall_assemble → via_wall_kitbox (J1 만 크게 돈다) → scan_kitbox_r
ASSEMBLY_J1_MAX = -100.0       # J1 이 이보다 작으면 조립 쪽
ASSEMBLY_NEAR_DEG = 10.0       # 조립 쪽 가르친 자세와 관절마다 이만큼 안이어야 돌아서 온다 (아니면 멈춘다)
WALL_ROUTE = ("via_wall_assemble", "via_wall_kitbox", "scan_kitbox_r")
# 카드 읽기 중에 멈춘 자리(card 자세 ~ 그 위 z 200)에서 시작하면, 카드 읽기가 끝날 때와 같은 길로 나온다:
# card 자세 방향 그대로 z 200 까지 수직으로 올라간 뒤 scan_workbox_r (2026-12-02 사용자 결정)
CARD_NEAR_XY_MM = 30.0         # card 자세와 x·y 거리
CARD_NEAR_RPY_DEG = 10.0       # card 자세와 rx·ry·rz 차이 (손으로 비틀어 놓은 자리는 아니어야 한다)
CARD_NEAR_Z_MARGIN_MM = 10.0   # card 자세 높이 - 이것 ~ CARD_ABOVE_Z + 이것 사이
GRIPPER_OPEN_MIN = 90          # 집기 전에 그리퍼 위치가 이 % 이상이어야 열린 것
SLOT_HOVER_Z = 150.0           # 칸 위에서 내리기 전·올린 뒤 높이 (2026-11-28 실행과 같다)
PLACE_MIN_Z = 82.0             # 놓을 때 이 아래로는 내려가지 않는다 (2026-11-30 사용자: 칸 위 확인에서 본 z 82.0 보다 더 내리지 않는다. 이전 70)
BOX_THETA_TOL = 15.0           # 키트박스 방향이 90° 에서 이보다 벗어나면 칸 찾기가 틀린 것으로 보고 멈춘다.
                               # 사람이 LIMO·박스를 놓아 조금 돌아갈 수 있다 (11-28 91°, 11-29 99°. 사용자: 화면으로 매번 다시 찾을 것)
BOX_SCORE_MAX = 10.0           # 박스 모델 맞춤 점수 [px] (11-28 실측 5.7)
# 칸 찾기 위치에 더할 칸별 보정 (dx, dy) [mm]. 환경 변수 FR5_KITBOX_PLACE_OFFSET="dx,dy" 를 주면 모든 칸에 그 값 하나를 쓴다 (덮어쓰기).
# 2026-11-30 사용자가 새 scan_kitbox_r (J1 -47.2°, TCP 486.5, -711.5, z 431.5, rx -152.5 ry 15.5 rz -174.2) 에서 찍은 사진
# (3장 평균 칸 위치: 1번 551.6,-688.5 / 2번 553.2,-648.5 / 3번 554.8,-605.5 / 4번 556.5,-562.1 / 5번 558.2,-518.6)으로
# 칸마다 위 z 84 에서 눈으로 맞춘 값. 맞춘 위치: 1번 544.38,-702.33 / 2번 543.0,-668.5 / 3번 541.6,-621.7 / 4번 544.3,-578.3 / 5번 546.0,-534.8.
# 이 값은 그 자세와 박스 모델(테두리 높이 80)에서 구한 것이라 scan_kitbox_r 자세나 칸 찾기 방법이 바뀌면 다시 맞춰야 한다.
# (이전: 전체 +y 1 mm. 2026-11-29 1번 칸에서 블루베리가 초록 끝 벽에 붙어 내려가 비상정지 → 사용자 지시)
# 2026-12-02 (아래 새 값): 오늘 칸 찾기(박스 방향 90.3°, 1번 550.1,-702.7 / 2번 549.9,-662.7 / 3번 549.7,-619.7 / 4번 549.5,-576.2 / 5번 549.3,-532.7) 기준.
# x: 사용자가 scan 자세와 같은 카메라 화면에서 "그리퍼 나사 중점이 슬롯 끝점들을 잇는 박스 중심선 위" 로 맞춰 "딱 좋아" 한 값 (z 130, rz -178.7).
#    1번 536.1 (보정 -14.0), 2번 539.9, 3번 539.7, 4번 539.5, 5번 539.3 (보정 -10.0).
# y: 사용자는 가로만 맞췄다. 긴 방향은 실제로 잘 들어간 포도(1번 -712.5)·레몬(2번 -678.6)·블루베리(3번 -631.8) 자리와 오늘 칸 찾기의 차이 평균 -12.5 를 전 칸에 쓴다
#    (칸 찾기 보정 -9.8 / -15.9 / -12.1). 4번은 -12.5 로 넣어서 잘 앉았다.
#    5번 (12-02 사용자): 파인애플이 -12.5 로 넣었더니 박스 끝 벽 쪽으로 약 8 mm 붙어 앉아, 칸 위 (540.6,-545.8)에서 +y 8 mm 이동한 자리를 5번 칸 중심으로 승인 → y -4.5.
# 2026-12-03 (초록 선 기준 칸 찾기로 바뀐 뒤): 빈 박스 칸 찾기(14:26, 방향 89.4°, 점수 4.34, 4번 560.0,-565.5 / 5번 560.5,-522.0)와
#   사용자가 칸 위 z 150 에서 눈으로 맞춘 자리의 차이.
#   5번: (541.5, -534.6) "맞아" → (-19.0, -12.6). 12-03 오전 (-10, -4.5) 로 넣은 파인애플이 빨간 끝 모서리에 걸릴 뻔했다.
#   4번: (541.0, -578.0) 에 넣은 스타푸르트를 보고 "-y, +x 로 3 mm" → (544.0, -581.0) → (-16.0, -15.5).
#   1~3번은 아직 새 칸 찾기로 확인하지 않았다 (12-02 값 그대로).
PLACE_OFFSETS_MORNING = light_profile.PROFILES["morning"]["place_offsets"]   # 값은 ros/vision/light_profile.py
# 2026-12-04 저녁 시간의 오프셋 (00:5x, 실내등만 켠 상태). 위 오전 값으로 넣은 딸기가 1번 칸 -x 쪽 모서리에 걸렸다.
#   빈 박스 칸 찾기 (548.9, -707.7) 방향 90.7°, 점수 2.99 px 에서 칸마다 z 110 으로 가 사용자가
#   "그리퍼의 x 표시(두 나사 가운데)와 키트박스 모서리의 x 표시가 맞는다"고 확인한 자리.
#   1번 (547.6, -703.2) → x -1.0. 2~5번은 같은 규칙(칸 중심 x - 1.1)으로 간 자리를 사용자가 "맞아".
#   y 는 오전 값 그대로 (이번에 확인하지 않음).
PLACE_OFFSETS_EVENING = light_profile.PROFILES["night"]["place_offsets"]
PLACE_OFFSETS = light_profile.get("place_offsets")     # 아침/밤은 light_profile.py 에서 고른다
PLACE_SHIFT = light_profile.get("place_shift")         # 표에 더하는 공통 보정
SLOT_SHIFT = light_profile.get("slot_shift")           # 칸별로 더 더하는 보정
# (이전 값, 11-30 새 scan_kitbox_r 에서 눈으로 맞춘 것: {1: (-7.2, -13.8), 2: (-10.2, -20.0), 3: (-13.2, -16.2), 4: (-12.2, -16.2), 5: (-12.2, -16.2)})
EDGE_RETRIES = 2              # 앞 테두리가 허용을 넘을 때 그리퍼를 고쳐 돌려 다시 확인하는 최대 횟수 (이전 1)
EDGE_TOL_DEG = 5.0             # 납작한 재료: 앞 테두리와 손가락 닫힘 방향 차이 허용 (사용자 규칙 5°)
FLAT_FACE_DIR_PLAN = 70.7
ANCHOR_FILE = "kitbox_placed.json"   # results/kitting/ 아래. 실제로 넣은 칸 자리 (칸 찾기 보정의 기준)
ANCHOR_MAX_AGE_S = 3 * 3600          # 이보다 오래된 기준은 쓰지 않는다 (LIMO 가 움직였을 수 있다)
ANCHOR_SHIFT_MIN_MM = 3.0            # 새로 찾은 칸이 기준과 이보다 다르면 기준에 맞춰 옮긴다
ANCHOR_SHIFT_MAX_MM = 15.0           # 이보다 다르면 LIMO·박스가 움직인 것 → 멈춘다
# 칸 찾기가 칸 하나만큼 밀려 맞는 경우 (2026-12-02: 포도를 1번 칸에 넣은 뒤 1번 칸이 '모름' 으로 보이자
# 박스 모델이 칸 하나(약 44 mm) 옆으로 맞춰져, 차 있는 칸이 [2, 4] 로 나오고 KITBOX_MOVED 로 멈췄다. 실제는 [1, 3]).
# 한 칸 밀어서 이미 넣은 칸 자리와 이만큼 안으로 맞고, 사진의 차 있는 칸도 넣은 칸과 같을 때만 바로잡는다.
SLIP_MATCH_MM = 10.0
CONNECT_TRIES = arm.CONNECT_TRIES
CARD_POSE = "card"
CARD_ABOVE_Z = 200.0           # card 자세 위에서 내려가기 전 높이 (작업박스 벽·카드 위로 지나가게)
CARD_STATE_FILE = "card_state.json"
CARD_READ_TIMEOUT_S = 40.0     # 서비스 응답까지 (노드 자체 read_timeout_s 15 + 여유)
WAIT_POLL_S = 5.0              # LIMO 기다리는 동안 키트박스를 찍는 간격
WAIT_STABLE_N = 3              # 빈 박스가 이만큼 연속 같은 자리(WAIT_STABLE_MM 안)로 보이면 돌아온 것
WAIT_STABLE_MM = 5.0
WAIT_SETTLE_S = 5.0            # 돌아온 것으로 본 뒤 LIMO 가 완전히 설 때까지
BASE_RZ = -109.29              # scan_workbox_r 의 rz (orient_check base). 90° 돌릴 때 이쪽에 가까운 것을 먼저      # 계획만 위치를 얻을 때 넘기는 값 (위치에는 영향 없음)


# 멈춤 예외는 pick_item·hover_check 와 같은 클래스 하나다 (arm.Stop). 따로 두면 run_kitting 이 그쪽 멈춤을 잡지 못한다.
Stop = arm.Stop


# ---------------------------------------------------------------- 도구 호출
def stream(cmd: list[str], what: str, cwd: Path) -> tuple[int, str]:
    """하위 스크립트를 실행하며 출력을 그대로 보여 주고 모은다."""
    print(f"  $ {' '.join(Path(c).name if i == 1 else c for i, c in enumerate(cmd[1:], 1))}")
    p = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=os.environ.copy())
    lines = []
    try:
        for line in p.stdout:
            print("    " + line.rstrip())
            lines.append(line)
        return p.wait(), "".join(lines)
    except KeyboardInterrupt:
        stop_child(p)
        raise


CHILD_STOP_GRACE_S = 0.5      # 터미널 Ctrl+C 는 하위 스크립트도 같이 받는다 → 그만큼 기다린 뒤에도 돌고 있을 때만 넘긴다
CHILD_STOP_WAIT_S = 60.0


def stop_child(p: subprocess.Popen) -> None:
    """run_kitting 만 멈춤 신호(SIGINT)를 받았을 때 (실행기가 보냄) 하위 스크립트에도 넘기고, 그 정리가 끝날 때까지 출력을 받는다.
    먼저 끝내 버리면 하위 스크립트가 출력할 곳을 잃어(BrokenPipeError) 기록·결과 줄 없이 죽는다."""
    try:
        p.wait(timeout=CHILD_STOP_GRACE_S)
    except subprocess.TimeoutExpired:
        print("    [중단] 하위 단계에도 멈춤 신호를 보냅니다")
        p.send_signal(signal.SIGINT)
    try:
        for line in p.stdout:
            print("    " + line.rstrip())
        p.wait(timeout=CHILD_STOP_WAIT_S)
    except (subprocess.TimeoutExpired, KeyboardInterrupt, OSError, ValueError):
        pass


def child_result(code: int, out: str, what: str, default_code: str) -> dict:
    """하위 스크립트(pick_item·orient_check)의 결과 한 줄(run_result)을 읽는다. 실패면 그 원인 코드 그대로 멈춘다.
    (2026-12-02 전에는 출력 문구를 정규식으로 읽어, 문구가 바뀌면 흐름이 깨지고 원인 코드는 PICK_FAILED 등으로 뭉개졌다)"""
    r = RR.parse(out)
    if r is None:
        raise Stop(f"{what}: 결과 줄이 없습니다 (종료 코드 {code})",
                   "MOTION_STOPPED" if P.motion_stopped(out) else default_code)
    if not r.get("ok"):
        raise Stop(f"{what}: {r.get('reason') or '이유 없음'}", r.get("code") or default_code)
    return r


def tool(args: list[str], what: str, step: str, slot: int | None = None) -> str:
    """C++ 도구 실행 (arm.run_tool, 칸 번호를 GLR_SLOT 으로 넘긴다). 실패하면 멈춘다."""
    return arm.run_tool(args, what, step, slot)


def goto(pose: str, step: str, slot: int | None = None) -> None:
    tool(["pose_tool", "goto", pose, "--auto-mode"], f"{pose} 로 이동", step, slot)


def move_to(x: float, y: float, z: float, rz: float, what: str, step: str, slot: int | None = None,
            min_z: float = P.B.FLOOR_Z + 2, max_travel: float = 200.0) -> None:
    """수직 그리퍼 직선 이동 (nudge_tool to). 닿는지는 nudge_tool 이 움직이기 전에 보고, 닿지 않으면 UNREACHABLE 로 멈춘다.
    (2026-11-29: 미리 P.reachable 로 확인하던 것을 뺐다. 확인 한 번이 FR5 접속 약 4 초)"""
    tool(["nudge_tool", "to", f"--ax={x:.1f}", f"--ay={y:.1f}", f"--az={z:.1f}", f"--arx={P.VERTICAL_RX}", "--ary=0",
          f"--arz={rz:.2f}", f"--min-z={min_z:.0f}", f"--max-travel={max_travel:.0f}"], what, step, slot)


def gripper_info() -> tuple[bool, int]:
    """(활성화 여부, 위치 [%] 100 = 열림). gripper_tool info 를 읽는다 (움직이지 않음)."""
    for _ in range(CONNECT_TRIES):
        r = FR.run(["gripper_tool", "info"])
        m = re.search(r"현재 위치 \[%\]\s*:\s*(-?\d+)", r.stdout)
        a = re.search(r"활성화 상태\s*:\s*오류 \d+, 상태 (\d+)", r.stdout)
        if m and a:
            return a.group(1) == "1", int(m.group(1))
        time.sleep(1.0)
    raise Stop("그리퍼 상태를 읽지 못했습니다 (gripper_tool info).", "RPC_READ_FAIL")


def gripper_pos() -> int:
    return gripper_info()[1]


def gripper_ready_empty_hand() -> None:
    """빈손일 때만 부른다 (키트박스 위, 시작 전). 꺼져 있으면 켜고, 열려 있지 않으면 100 % 연다."""
    index = os.environ.get("FR5_GRIPPER_INDEX", "1")
    active, pos = gripper_info()
    if not active:
        print("  그리퍼가 꺼져 있어 켭니다 (gripper_tool act 1)")
        tool(["gripper_tool", "act", "1", "--index", index], "그리퍼 켜기", "gripper")
        time.sleep(1.0)
        active, pos = gripper_info()
        if not active:
            raise Stop("그리퍼를 켜지 못했습니다.", "GRIPPER_NOT_ACTIVE")
    if pos < GRIPPER_OPEN_MIN:
        tool(["gripper_tool", "move", "100", "--index", index], "그리퍼 열기 (빈손)", "gripper")
        pos = gripper_pos()
    if pos < GRIPPER_OPEN_MIN:
        raise Stop(f"그리퍼가 열리지 않습니다 ({pos} %).", "GRIPPER_NOT_OPEN")
    print(f"  그리퍼 준비: 켜짐, {pos} %")


def near_pose(pose: str, tol: float = START_TOL_MM) -> bool:
    xyz, _ = P.read_tcp()
    want = TaughtPoses(VisionSettings.from_env().pose_file).tcp(pose)[0]
    return float(np.linalg.norm(np.array(xyz) - np.array(want))) <= tol


def assembly_side_pose(joints: list[float], poses: TaughtPoses) -> str | None:
    """지금 관절이 조립 쪽(J1 < -100°) 가르친 자세 중 하나와 관절마다 10° 안이면 그 자세 이름, 아니면 None.
    가르친 자세 근처가 아닌 곳(손으로 아무 데나 옮겨 둔 자리)에서는 경로를 확인한 적이 없으므로 돌아서 오지 않는다."""
    if joints[0] >= ASSEMBLY_J1_MAX:
        return None
    best, best_diff = None, ASSEMBLY_NEAR_DEG
    for name in poses.names():
        want = poses.joints(name)
        if want[0] >= ASSEMBLY_J1_MAX:
            continue
        diff = max(abs(a - b) for a, b in zip(joints, want))
        if diff <= best_diff:
            best, best_diff = name, diff
    return best


def angle_diff(a: float, b: float) -> float:
    return abs((a - b + 180.0) % 360.0 - 180.0)


def card_area(xyz: list[float], rpy: list[float], card_xyz: list[float], card_rpy: list[float]) -> bool:
    """카드 읽기 중에 멈춘 자리인가: card 자세 바로 위(x·y 30 mm 안), 높이 card 자세 ~ z 200, 방향이 card 자세와 같다."""
    dxy = float(np.hypot(xyz[0] - card_xyz[0], xyz[1] - card_xyz[1]))
    in_z = card_xyz[2] - CARD_NEAR_Z_MARGIN_MM <= xyz[2] <= CARD_ABOVE_Z + CARD_NEAR_Z_MARGIN_MM
    same_dir = all(angle_diff(a, b) <= CARD_NEAR_RPY_DEG for a, b in zip(rpy, card_rpy))
    return dxy <= CARD_NEAR_XY_MM and in_z and same_dir


# 시작 자세가 아닐 때 돌아오는 길. ("card", None) 또는 ("assembly", 가까운 자세 이름). 확인된 자리만 있다.
Recovery = tuple[str, str | None]


def start_position() -> tuple[bool, bool, Recovery | None]:
    """(scan_kitbox_r 인가, scan_workbox_r 인가, 시작 자세가 아니면 돌아오는 길)"""
    at_kit, at_work = near_pose(KIT_POSE), near_pose(WORK_POSE)
    if at_kit or at_work:
        return at_kit, at_work, None
    xyz, rpy = P.read_tcp()
    card_xyz, card_rpy = card_tcp()
    if card_area(xyz, rpy, card_xyz, card_rpy):
        return False, False, ("card", None)
    joints, poses = P.read_joints(), TaughtPoses(VisionSettings.from_env().pose_file)
    near = assembly_side_pose(joints, poses)
    if near:
        return False, False, ("assembly", near)
    if on_transit(joints, poses.joints(WORK_POSE), poses.joints(KIT_POSE)):
        return False, False, ("transit", None)
    route = known_route(joints, xyz, rpy, poses, kit_slots(), reachable_pose)
    return False, False, (("route", route) if route else None)


# 벽 돌아가는 길의 이동 구간 (출발, 도착) → 시작 자세까지 이어 갈 자세들
WALL_SEGMENTS = ((("via_wall_kitbox", "scan_kitbox_r"), ("scan_kitbox_r",)),
                 (("via_wall_assemble", "via_wall_kitbox"), ("via_wall_kitbox", "scan_kitbox_r")),
                 (("scan_limo", "via_wall_assemble"), ("via_wall_assemble", "via_wall_kitbox", "scan_kitbox_r")))
SLOT_NEAR_MM = 40.0       # 칸 중심에서 이 안 (놓는 보정 포함)
SLOT_TOP_Z = 150.0        # 칸에 넣고 올라오는 높이. 낮으면 여기까지 수직으로 올린 뒤 scan_kitbox_r


def kit_slots() -> list:
    """마지막으로 믿은 칸 위치 [(x, y)]. 없으면 빈 목록."""
    try:
        data = json.loads((P.F.results_dir() / "kitbox_trusted.json").read_text())
        return [(float(x), float(y)) for x, y in data["slots"]]
    except (OSError, ValueError, KeyError, TypeError):
        return []


# 위의 어느 것도 아닌 앞쪽(작업박스·키트박스 쪽)의 자리: 거의 수직이면 곧게 올린 뒤 간다
FRONT_J1 = (-75.0, 60.0)             # scan_kitbox_r(-47) ~ scan_workbox_r(-1) 의 팔 방향. 벽 너머·카드 쪽은 들어가지 않는다
FRONT_X, FRONT_Y = (430.0, 870.0), (-760.0, 320.0)
FRONT_TILT_DEG = 15.0
FRONT_LIFTS = (250.0, 220.0, 200.0, 180.0)
FRONT_MIN_Z = 180.0                  # 이 높이까지 올릴 수 없으면 옆으로 가지 않는다


def front_route(joints: list, xyz: list, rpy: list, reach=None) -> list | None:
    tilted = max(angle_diff(rpy[0], 180.0), angle_diff(rpy[1], 0.0)) > FRONT_TILT_DEG
    inside = FRONT_J1[0] <= joints[0] <= FRONT_J1[1] and FRONT_X[0] <= xyz[0] <= FRONT_X[1] and FRONT_Y[0] <= xyz[1] <= FRONT_Y[1]
    if tilted or not inside:
        return None
    back = [["pose_tool", "goto", KIT_POSE if xyz[1] < -350.0 else WORK_POSE, "--auto-mode"]]
    for z in FRONT_LIFTS:
        if z <= xyz[2] + 1.0:
            break
        if reach is None or reach(xyz[0], xyz[1], z, *rpy):
            return [["nudge_tool", "to", f"--ax={xyz[0]:.1f}", f"--ay={xyz[1]:.1f}", f"--az={z:.1f}", f"--arx={rpy[0]:.2f}",
                     f"--ary={rpy[1]:.2f}", f"--arz={rpy[2]:.2f}", "--min-z=0", f"--max-travel={z - xyz[2] + 20:.0f}"], *back]
    return back if xyz[2] >= FRONT_MIN_Z - 1.0 else None


def known_route(joints: list, xyz: list, rpy: list, poses: TaughtPoses, slots: list, reach=None) -> list | None:
    """중간에 멈춘 자리에서 시작 자세로 가는, 아는 길의 도구 명령들. 아는 길이 없으면 None (움직이지 않는다).
      - 작업박스 위 (집다가 멈춤): goto_kitbox 의 길 (수직으로 올린 뒤 scan_workbox_r)
      - 키트박스 칸 위, 수직 그리퍼 (넣다가 멈춤): 내려간 길을 그대로 올라와 scan_kitbox_r
      - 벽 돌아가는 길의 이동 중: 남은 자세를 차례로"""
    try:
        route = GK.plan(xyz, rpy, poses.tcp(WORK_POSE), poses.tcp(KIT_POSE))
        if route:
            return route
    except GK.arm.Stop:
        pass
    vertical = angle_diff(rpy[0], 180.0) <= GK.VERTICAL_TOL_DEG and angle_diff(rpy[1], 0.0) <= GK.VERTICAL_TOL_DEG
    over_slot = any(float(np.hypot(xyz[0] - x, xyz[1] - y)) <= SLOT_NEAR_MM for x, y in slots)
    if vertical and over_slot and xyz[2] <= SLOT_TOP_Z + 10.0:
        back = [["pose_tool", "goto", KIT_POSE, "--auto-mode"]]
        if xyz[2] >= SLOT_TOP_Z - 1.0:
            return back
        lift = ["nudge_tool", "to", f"--ax={xyz[0]:.1f}", f"--ay={xyz[1]:.1f}", f"--az={SLOT_TOP_Z:.1f}", f"--arx={rpy[0]:.2f}",
                f"--ary={rpy[1]:.2f}", f"--arz={rpy[2]:.2f}", f"--min-z={PLACE_MIN_Z:.0f}", f"--max-travel={SLOT_TOP_Z - xyz[2] + 20:.0f}"]
        return [lift, *back]
    for (a, b), rest in WALL_SEGMENTS:
        if on_transit(joints, poses.joints(a), poses.joints(b)):
            return [["pose_tool", "goto", name, "--auto-mode"] for name in rest]
    return front_route(joints, xyz, rpy, reach)


TRANSIT_TOL_DEG = 1.0     # 두 자세 사이 관절 이동 선에서 이보다 벗어났으면 아는 길이 아니다


def on_transit(joints: list[float], a: list[float], b: list[float], tol: float = TRANSIT_TOL_DEG) -> bool:
    """pose_tool goto 가 a <-> b 로 가는 관절 직선 위에서 멈춘 자리인가 (비상정지로 이동 중에 선 경우)."""
    d = [y - x for x, y in zip(a, b)]
    k = sum((j - x) * v for j, x, v in zip(joints, a, d)) / (sum(v * v for v in d) or 1.0)
    k = min(1.0, max(0.0, k))
    return max(abs(j - (x + v * k)) for j, x, v in zip(joints, a, d)) <= tol


def describe_recovery(recovery: Recovery) -> str:
    kind, near = recovery
    if kind == "transit":
        return f"{WORK_POSE} ↔ {KIT_POSE} 이동 중에 멈춘 자리 → 같은 길로 {WORK_POSE}"
    if kind == "route":
        return "중간에 멈춘 자리 → " + " → ".join("수직으로 올림" if c[0] == "nudge_tool" else c[2] for c in near)
    if kind == "card":
        return f"카드 자세 위 → 그 방향 그대로 z {CARD_ABOVE_Z:.0f} 까지 올림 → {WORK_POSE}"
    return f"조립 쪽({near} 근처) → {' → '.join(WALL_ROUTE)} (벽을 피해 돌아서 옴)"


def recover(recovery: Recovery) -> tuple[bool, bool]:
    """시작 자세로 돌아온다. 사람이 비상정지를 들고 있어야 한다. 돌아온 뒤의 (at_kit, at_work)."""
    kind, near = recovery
    print(f"\n[경로] 시작 자세가 아니어서 돌아옵니다: {describe_recovery(recovery)}")
    runlog.event("start_route", result="info", detail={"kind": kind, "from_near": near})
    act, pos = gripper_info()
    if act and pos < GRIPPER_OPEN_MIN:      # 과일을 든 채 옮기지 않는다 (어디서 멈췄는지에 따라 부딪히거나 떨어뜨린다)
        raise Stop(f"그리퍼가 닫혀 있어 돌아오지 않습니다 ({pos} %). 과일을 손으로 빼고 그리퍼를 연 뒤 다시 누르세요.", "RECOVER_HOLDING")
    if kind == "route":
        for command in near:
            tool(command, "아는 길로 돌아오기", "start_route")
        return near[-1][2] == KIT_POSE, near[-1][2] == WORK_POSE
    if kind == "transit":
        goto(WORK_POSE, "start_route")
        return False, True
    if kind == "card":
        xyz, rpy = card_tcp()
        tool(["nudge_tool", "to", f"--ax={xyz[0]:.1f}", f"--ay={xyz[1]:.1f}", f"--az={CARD_ABOVE_Z:.1f}", f"--arx={rpy[0]:.2f}",
              f"--ary={rpy[1]:.2f}", f"--arz={rpy[2]:.2f}", "--min-z=0", "--max-travel=300"], "card 자세 위로", "start_route")
        goto(WORK_POSE, "start_route")
        return False, True
    for pose in WALL_ROUTE:
        goto(pose, "start_route")
    return True, False


NOT_AT_START = (f"팔이 {KIT_POSE} 나 {WORK_POSE}, 카드 자세 위, 또는 조립 쪽 가르친 자세 근처(관절마다 {ASSEMBLY_NEAR_DEG:.0f}° 안)에 "
                "있어야 시작합니다 (그 밖의 자리에서는 돌아오는 길을 확인한 적이 없음).")


def fr5_run(*args: str) -> None:
    """실행 로그 명령 (analysis.fr5_run). 실패하면 멈춘다 (RUN_LOG_FAILED)."""
    r = subprocess.run([sys.executable, "-m", "analysis.fr5_run", *args], cwd=REPO)
    if r.returncode != 0:
        hint = (" 이전 실행 로그가 열린 채 남았을 수 있습니다. 확인 후: python3 -m analysis.fr5_run end fail --reason \"<이유>\""
                if args and args[0] == "start" else "")
        raise Stop(f"실행 로그 '{args[0] if args else ''}' 명령이 실패했습니다 (종료 코드 {r.returncode}).{hint}", "RUN_LOG_FAILED")


def fr5_run_safe(*args: str) -> None:
    """멈춘 뒤 정리할 때의 실행 로그 명령: 실패해도 알리기만 하고 예외를 내지 않는다 (정리 중 다른 예외로 [멈춤] 줄을 잃지 않게)."""
    try:
        fr5_run(*args)
    except Exception as e:  # noqa: BLE001
        print(f"  [기록] {e}", file=sys.stderr)


# ---------------------------------------------------------------- 단계
def load_anchors() -> dict[int, tuple[float, float]]:
    """이미 재료를 넣은 칸의 실제 칸 중심 (넣은 TCP − 칸 위치 보정). 오래된 것은 버린다."""
    f = P.F.results_dir() / ANCHOR_FILE
    if not f.exists():
        return {}
    data = json.loads(f.read_text())
    now = time.time()
    return {int(k): tuple(v["xy"]) for k, v in data.items() if now - v["time"] <= ANCHOR_MAX_AGE_S}


def save_anchor(slot: int, xy: tuple[float, float], reset: bool = False) -> None:
    f = P.F.results_dir() / ANCHOR_FILE
    data = {} if reset or not f.exists() else json.loads(f.read_text())
    if slot:
        data[str(slot)] = {"xy": [round(xy[0], 1), round(xy[1], 1)], "time": time.time(),
                           "at": time.strftime("%Y-%m-%d %H:%M:%S")}
    f.write_text(json.dumps(data, ensure_ascii=False, indent=1))


def slot_slip(slots: list[tuple[float, float]], occupied: list, anchors: dict[int, tuple[float, float]]) -> int:
    """칸 찾기가 칸 하나만큼 밀렸으면 k (+1 또는 -1, 진짜 n번 칸 = 찾은 n+k번 칸), 아니면 0.
    셋 다 맞을 때만: (1) 한 칸 밀면 이미 넣은 칸 자리와 SLIP_MATCH_MM 안 (2) 밀어서 본 차 있는 칸이 넣은 칸과 같다
    (넣은 칸이 '비어 있음' 이면 안 되고, 넣지 않은 칸이 '차 있음' 이면 안 된다) (3) 넣은 칸 중 하나 이상은 사진에서도 '차 있음'."""
    if not anchors or len(slots) < 2:
        return 0
    pts = np.array(slots, float)
    if max(float(np.linalg.norm(pts[a - 1] - np.array(xy))) for a, xy in anchors.items()) <= ANCHOR_SHIFT_MAX_MM:
        return 0            # 밀리지 않았다 (평소의 작은 흔들림은 anchor_slots 가 맞춘다)
    pitch = (pts[-1] - pts[0]) / (len(pts) - 1)
    for k in (1, -1):
        shifted = pts + k * pitch
        if max(float(np.linalg.norm(shifted[a - 1] - np.array(xy))) for a, xy in anchors.items()) > SLIP_MATCH_MM:
            continue
        real = [occupied[n + k] if 0 <= n + k < len(occupied) else None for n in range(len(pts))]
        if any(real[a - 1] is False for a in anchors):
            continue
        if any(o is True and (n + 1) not in anchors for n, o in enumerate(real)):
            continue
        if not any(real[a - 1] is True for a in anchors):
            continue
        return k
    return 0


def anchor_slots(slots: list[tuple[float, float]], anchors: dict[int, tuple[float, float]], confirm: bool):
    """칸 찾기는 박스 모델 맞춤이라 같은 사진 조건에서도 몇 mm·몇 도 흔들린다 (2026-11-29: 박스가 그대로인데 x −6 mm →
    오렌지가 박스 모서리에 걸려 사용자가 비상정지. 방향도 98~103° 로 바뀌어 먼 칸일수록 더 틀린다).
    이미 넣은 칸이 있으면 그 실제 자리에 맞춰 옮긴다: 1개면 평행 이동만, 2개 이상이면 회전 + 평행 이동 (2D 강체 맞춤)."""
    if not anchors:
        return slots
    keys = sorted(anchors)
    src = np.array([slots[k - 1] for k in keys], float)
    dst = np.array([anchors[k] for k in keys], float)
    if len(keys) >= 2:
        sc, dc = src.mean(0), dst.mean(0)
        h = (src - sc).T @ (dst - dc)
        u, _, vt = np.linalg.svd(h)
        r = vt.T @ u.T
        if np.linalg.det(r) < 0:
            vt[-1] *= -1
            r = vt.T @ u.T
        t = dc - r @ sc
    else:
        r, t = np.eye(2), dst[0] - src[0]
    rot = float(np.degrees(np.arctan2(r[1, 0], r[0, 0])))
    moved = [r @ np.array(xy) + t for xy in slots]
    resid = float(np.max(np.linalg.norm(np.array([moved[k - 1] for k in keys]) - dst, axis=1)))
    shift = max(float(np.linalg.norm(m - np.array(xy))) for m, xy in zip(moved, slots))
    print(f"  이미 넣은 칸 {keys} 기준 맞춤: 회전 {rot:+.1f}°, 칸 최대 이동 {shift:.1f} mm, 기준 칸 남은 차이 {resid:.1f} mm")
    if shift > ANCHOR_SHIFT_MAX_MM or abs(rot) > 8.0:
        if confirm:
            runlog.event("place", result="fail", cause_code="KITBOX_MOVED",
                         detail={"rot_deg": round(rot, 1), "max_shift_mm": round(shift, 1)})
        raise Stop(f"이미 넣은 칸과 너무 다릅니다 (회전 {rot:+.1f}°, 이동 {shift:.0f} mm). LIMO·박스가 움직였거나 칸 찾기가 틀렸습니다.",
                   "KITBOX_MOVED")
    if shift < ANCHOR_SHIFT_MIN_MM:
        return slots
    if confirm:
        runlog.event("place", result="info", cause_code="KITBOX_FIT_ANCHORED",
                     detail={"rot_deg": round(rot, 2), "t_mm": np.round(t, 1).tolist(), "anchors": keys,
                             "max_shift_mm": round(shift, 1), "anchor_resid_mm": round(resid, 1)})
    return [(float(m[0]), float(m[1])) for m in moved]


FIT_PRIOR_FILE = "kitbox_fit_prior.json"   # results/kitting/ 아래. 마지막으로 정상으로 찾은 박스 자리 (x, y, 방향)
FIT_PRIOR_MAX_AGE_S = 3 * 3600


def load_fit_prior() -> tuple[float, float, float] | None:
    f = P.F.results_dir() / FIT_PRIOR_FILE
    try:
        d = json.loads(f.read_text())
        if time.time() - float(d["time"]) <= FIT_PRIOR_MAX_AGE_S:
            return float(d["x"]), float(d["y"]), float(d["theta"])
    except (OSError, ValueError, KeyError):
        pass
    return None


def save_fit_prior(fit) -> None:
    f = P.F.results_dir() / FIT_PRIOR_FILE
    f.write_text(json.dumps({"x": round(fit.x, 2), "y": round(fit.y, 2), "theta": round(fit.theta_deg, 2),
                             "score": round(fit.score, 2), "time": time.time(), "at": time.strftime("%Y-%m-%d %H:%M:%S")}, indent=1))


def fit_once(logdir: Path, quiet: bool = False):
    """scan_kitbox_r 에서 한 장 찍어 박스 맞춤 → (fit, 믿을 수 없음, 차 있는 칸, 사진 이름).
    2026-12-02: 칸에 재료가 들어가면 박스 윤곽 맞춤이 흔들려(방향 68°) 사이클이 멈췄다. 믿을 수 없게 나오면 마지막으로 정상이었던
    박스 자리(FIT_PRIOR_FILE, 3 시간 안) 둘레(±8 mm, ±4°)에서만 다시 맞추고, 그것이 정상이면 쓴다. 박스가 그보다 더 움직였으면 여전히 멈춘다."""
    settings = VisionSettings.from_env()
    tag = time.strftime("kitbox_%H%M%S")
    color, depth, xyz, rpy = P.capture(tag, logdir, frames=3)   # 칸 찾기는 컬러 경계선만 쓴다 (깊이 안 씀)
    cam = P.B.CameraPose.from_handeye(HandEye.load(settings.handeye_path, width=color.shape[1]), xyz, rpy)
    fit = K.find_slots(color, cam, K.RIM_Z_DEFAULT)
    bad = abs(fit.theta_deg - 90.0) > BOX_THETA_TOL or fit.score > BOX_SCORE_MAX
    if bad:
        prior = load_fit_prior()
        if prior is not None:
            fit2 = K.find_slots(color, cam, K.RIM_Z_DEFAULT, prior=prior)
            bad2 = abs(fit2.theta_deg - 90.0) > BOX_THETA_TOL or fit2.score > BOX_SCORE_MAX
            if not quiet:
                print(f"  [칸 찾기] 그대로는 믿을 수 없음 (방향 {fit.theta_deg:.1f}°, 점수 {fit.score:.2f} px) → 이전 정상 자리 "
                      f"({prior[0]:.1f}, {prior[1]:.1f}, {prior[2]:.1f}°) 둘레에서 다시: 방향 {fit2.theta_deg:.1f}°, 점수 {fit2.score:.2f} px"
                      + ("  → 이것도 믿을 수 없음" if bad2 else "  → 사용"))
            runlog.event("kitbox", result="info" if not bad2 else "fail", cause_code=None if not bad2 else "KITBOX_FIT_BAD",
                         detail={"stage": "prior_refit", "first": {"theta": round(fit.theta_deg, 1), "score": round(fit.score, 2)},
                                 "refit": {"theta": round(fit2.theta_deg, 1), "score": round(fit2.score, 2)}, "prior": list(prior)})
            if not bad2:
                fit, bad = fit2, False
    if fit.tape_uv is None and not quiet:
        # 2026-12-03: 초록 선(1번 칸 시작) 없이 맞추면 경계선 점수는 한 칸 밀린 자리가 더 좋을 수 있다 (스타푸르트가 3번으로 보였다)
        print("  [주의] 초록 선(1번 칸 시작)이 안 보여 칸 번호가 한 칸 밀렸을 수 있습니다")
    if not bad:
        save_fit_prior(fit)
    cv2.imwrite(str(logdir / f"{tag}_slots.jpg"), K.draw(color, cam, fit))
    _LAST_SHOT.update(photo=logdir / f"{tag}.npz", tape_uv=fit.tape_uv)
    full = [k + 1 for k, occ in enumerate(fit.occupied) if occ]
    if not quiet:
        print(f"  박스: ({fit.x:.1f}, {fit.y:.1f}) 방향 {fit.theta_deg:.1f}°, 테두리 z {fit.rim_z:.0f}, 맞춤 점수 {fit.score:.2f} px")
        for k, ((x, y), occ) in enumerate(zip(fit.slots, fit.occupied)):
            print(f"  {k + 1}번 칸: ({x:.1f}, {y:.1f})  {'모름' if occ is None else '차 있음' if occ else '비어 있음'}")
    return fit, bad, full, tag


TRUSTED_FIT_FILE = "kitbox_trusted.json"   # results/kitting/ 아래. 마지막으로 믿을 만하게 찾은 칸 자리와 그때 초록 선의 화면 위치
TRUSTED_TAPE_PX = 8.0                      # 같은 자세(scan_kitbox_r)에서 초록 선이 이 안이면 박스가 움직이지 않은 것
TRUSTED_MAX_AGE_S = 3 * 3600
_LAST_SHOT: dict = {}                       # fit_once 가 마지막으로 찍은 사진과 맞춤의 초록 선


def save_trusted(slots, tape_uv) -> None:
    if tape_uv is None:
        return
    (P.F.results_dir() / TRUSTED_FIT_FILE).write_text(json.dumps(
        {"slots": [[round(x, 1), round(y, 1)] for x, y in slots], "tape_uv": [round(float(v), 1) for v in tape_uv],
         "time": time.time(), "at": time.strftime("%Y-%m-%d %H:%M:%S")}, ensure_ascii=False, indent=1))


def trusted_slots(photo: Path):
    """박스가 그대로인데(초록 선이 같은 화면 자리) 칸 찾기만 흔들렸으면, 마지막으로 믿을 만했던 칸 자리. 아니면 None."""
    f = P.F.results_dir() / TRUSTED_FIT_FILE
    if not f.exists() or not Path(photo).exists():
        return None
    data = json.loads(f.read_text())
    if time.time() - data["time"] > TRUSTED_MAX_AGE_S:
        return None
    tu = np.array(data["tape_uv"], float)
    cands = K.green_tape_candidates(np.load(photo)["color"])
    d = min((float(np.linalg.norm(np.array(c, float) - tu)) for c in cands), default=None)
    if d is None or d > TRUSTED_TAPE_PX:
        return None
    return [tuple(xy) for xy in data["slots"]], d, data["at"]


def find_slots(logdir: Path, confirm: bool) -> list[tuple[float, float]]:
    """빈손, scan_kitbox_r 에서 찍어 다섯 칸 위치.
    2026-12-03 사용자 결정 (B): 재료가 들어간 박스는 맞춤이 흔들린다 (스타푸르트를 넣은 뒤 방향 80°, 옆으로 40 mm → KITBOX_MOVED).
    박스가 그대로면(초록 선이 같은 화면 자리) 처음 믿을 만하게 찾은 칸 자리를 그대로 쓴다. 초록 선이 옮겨졌으면 지금처럼 멈춘다."""
    try:
        slots = _find_slots(logdir, confirm)
    except Stop as e:
        if e.code not in ("KITBOX_MOVED", "KITBOX_FIT_BAD") or not _LAST_SHOT:
            raise
        got = trusted_slots(_LAST_SHOT["photo"])
        if got is None:
            raise
        slots, d, at = got
        print(f"  [칸 찾기] 이번 맞춤은 믿을 수 없지만 ({e.code}) 초록 선이 그대로({d:.1f} px)라 박스는 움직이지 않았습니다 "
              f"→ {at} 에 찾은 칸 자리를 씁니다")
        if confirm:
            runlog.event("kitbox", result="info", cause_code="KITBOX_TRUST_FIRST",
                         detail={"refused": e.code, "tape_px": round(d, 1), "trusted_at": at})
        return slots
    save_trusted(slots, _LAST_SHOT.get("tape_uv"))
    return slots


def _find_slots(logdir: Path, confirm: bool) -> list[tuple[float, float]]:
    t0 = time.monotonic()
    fit, bad, full, tag = fit_once(logdir)
    if confirm:
        runlog.vision("kitbox", "found" if not bad else "bad_fit", score=round(fit.score, 2),
                      latency_s=time.monotonic() - t0, cause_code="KITBOX_FIT_BAD" if bad else None,
                      detail={**fit.summary(), "slot_stats": fit.slot_stats, "photo": str(logdir / f"{tag}.npz"),
                              "occupied_seen": full})
    if bad:
        raise Stop(f"키트박스 칸 찾기가 믿을 만하지 않습니다 (방향 {fit.theta_deg:.1f}°, 점수 {fit.score:.2f} px). "
                   f"사진: {logdir / (tag + '_slots.jpg')}", "KITBOX_FIT_BAD")
    if full:
        print(f"  사진에서 차 있다고 본 칸: {full}")
    slots = [(float(x), float(y)) for x, y in fit.slots]
    anchors = load_anchors()
    k = slot_slip(slots, list(fit.occupied), anchors)
    if k:
        pts = np.array(slots)
        pitch = (pts[-1] - pts[0]) / (len(pts) - 1)
        slots = [(float(x), float(y)) for x, y in pts + k * pitch]
        real = [n + 1 for n in range(len(slots)) if 0 <= n + k < len(fit.occupied) and fit.occupied[n + k]]
        print(f"  [칸 찾기] 칸 하나만큼 밀려 맞춰졌습니다 ({'+' if k > 0 else '-'}1칸, {float(np.linalg.norm(pitch)):.1f} mm). "
              f"이미 넣은 칸 {sorted(anchors)} 에 맞춰 바로잡습니다 → 차 있는 칸 {real}")
        if confirm:
            runlog.event("kitbox", result="info", cause_code="KITBOX_SLOT_SLIP",
                         detail={"k": k, "pitch_mm": round(float(np.linalg.norm(pitch)), 1), "anchors": sorted(anchors),
                                 "occupied_seen": full, "occupied_fixed": real})
        save_fit_prior(_Shifted(fit, k * pitch))        # 다음 다시 맞춤의 기준도 바로잡은 자리로
    return anchor_slots(slots, anchors, confirm)


class _Shifted:
    """칸 하나만큼 밀린 맞춤을 바로잡은 박스 자리 (save_fit_prior 가 x, y, theta_deg, score 만 읽는다)."""

    def __init__(self, fit, delta):
        self.x, self.y = float(fit.x + delta[0]), float(fit.y + delta[1])
        self.theta_deg, self.score = fit.theta_deg, fit.score


def pick_ball(item: str) -> None:
    code, out = stream([sys.executable, str(HERE / "pick_item.py"), item, "--confirm-motion"], f"{item} 집기", HERE.parent)
    r = child_result(code, out, f"{item} 집기", "PICK_FAILED")
    if r.get("mode") != "grasp":
        raise Stop(f"{item}: pick_item 이 집지 않고 끝났습니다 ({r.get('mode')}).", "PICK_FAILED")


def wrap(a: float) -> float:
    return (a + 180.0) % 360.0 - 180.0


def orient(item: str, x: float, y: float, rz: float | None) -> tuple[float, float | None, str]:
    """orient_check 실행 → (잡을 rz, 앞 테두리 차이 deg 또는 None, 확인 사진 경로)."""
    cmd = [sys.executable, str(HERE / "orient_check.py"), item, f"{x:.1f}", f"{y:.1f}", "--confirm-motion"]
    if rz is not None:
        # 2026-12-03: 166.9 + 19.7 = 186.6 을 그대로 넘겨 역운동학 해 없음 → 반대 각도(6.6)로 손목을 160° 돌리다 고장 1/19.
        # -180~180 으로 접어 넘긴다 (186.6 → -173.4).
        cmd.insert(-1, f"--rz={wrap(rz):.2f}")
    code, out = stream(cmd, f"{item} 방향 확인", HERE.parent)
    r = child_result(code, out, f"{item} 방향 확인", "ORIENT_FAILED")
    off = r.get("edge_off")
    return float(r["rz"]), (None if off is None else float(off)), str(r["photo"])


def _aspect_pick(item: str, photo_a: str, photo_b: str) -> int | None:
    """두 사진의 가로/세로 판단이 한쪽 민무늬, 한쪽 무늬면 민무늬 쪽 (0 또는 1). 아니면 None."""
    fa, fb = FC.classify(photo_a, item)[1], FC.classify(photo_b, item)[1]
    pair = (fa.get("by_aspect"), fb.get("by_aspect"))
    return {("plain", "pattern"): 0, ("pattern", "plain"): 1}.get(pair)


FACE_REVIEW_DEG = 15.0   # 앞 테두리가 이만큼 넘게 틀어진 확인 사진은 정면 판단에 쓰지 않고, 그만큼 돌려 한 번 더 찍는다


def look(item: str, x: float, y: float, rz: float | None) -> tuple[float, float | None, str, str]:
    """확인 자세에서 찍고 정면 판단 → (rz, 앞 테두리 차이, 사진, 판단).
    2026-12-04 사용자 결정: 스타푸르트 rz -19.3 은 민무늬 면이 앞인데 재료가 손가락과 29.7° 틀어져 별 모서리가 옆으로 보여
    무늬로 판단되었고, 다른 쪽(무늬)과 함께 (pattern, pattern) 으로 멈췄다. 앞 테두리 차이가 FACE_REVIEW_DEG 를 넘으면
    그만큼 돌린 자세에서 다시 찍어 그 사진으로 판단한다. 돌린 자세에 닿지 않으면 처음 사진의 판단을 그대로 쓴다."""
    rz, off, photo = orient(item, x, y, rz)
    verdict = face(item, photo, rz)
    if off is not None and abs(off) > FACE_REVIEW_DEG:
        print(f"  앞 테두리가 {off:+.1f}° 틀어져 정면 판단을 믿지 않습니다 → rz {wrap(rz + off):.1f} 에서 다시 확인")
        try:
            rz2, off2, photo2 = orient(item, x, y, rz + off)
        except Stop as e:
            if e.code != "UNREACHABLE":
                raise
            print(f"  rz {wrap(rz + off):.1f} 에 닿지 않음 → 처음 판단({verdict})을 씁니다")
            return rz, off, photo, verdict
        runlog.vision("face", "review", detail={"from_rz": round(rz, 2), "edge_off": round(off, 1), "to_rz": round(rz2, 2)})
        rz, off, photo = rz2, off2, photo2
        verdict = face(item, photo, rz)
    return rz, off, photo, verdict


def face(item: str, photo: str, rz: float) -> str:
    verdict, feat = FC.classify(photo, item)
    print(f"  정면 판단 (rz {rz:.1f}): {verdict}  {feat}")
    runlog.vision("face", verdict, cause_code=None if verdict != "unknown" else "FACE_UNKNOWN",
                  detail={"grip_rz": round(rz, 2), "photo": photo, **feat})
    return verdict


# 2026-12-03 사용자 결정: 딸기를 1번 칸에 넣을 때만 칸 위 기다리는 높이를 z 110 부터 시도한다.
# scan_kitbox_r → 1번 칸 위 z 150 직선 이동이 컨트롤러 고장 1/33 (MoveL 185)으로 멈췄고, 같은 자리 z 110 은 바로 됐다.
# (12-01 에도 1번 칸 운반 중 같은 고장. LIMO 가 밀려 1번 칸이 팔에서 멀어진 상태였다)
HOVER_Z_FIRST = {("strawberry", 1): 110.0}


def hover_z_candidates(item: str, slot: int) -> tuple:
    first = HOVER_Z_FIRST.get((item, slot))
    if first is None:
        return PL.HOVER_Z_CANDIDATES
    return tuple(z for z in PL.HOVER_Z_CANDIDATES if z <= first)


SKIP_CROSS_CHECK = True   # 규칙 재료: 첫 자세가 plain 이면 rz±90 교차 확인을 건너뛴다


def balls_first(items: list[str]) -> list[str]:
    """카드 순서 대신 둥근 재료(공 모양)를 먼저, 납작한 재료를 뒤로 (각 무리 안에서는 카드 순서 그대로).
    2026-12-01 사용자 지시: 막대기(카드) 순서대로 하지 말고 둥근 것부터 잡아서 적재한다. 칸 순서는 상관없다 (card_orders.json)."""
    return sorted(items, key=lambda i: 1 if P.FRUITS[i].get("flat") else 0)


SLOT_FINAL: dict[int, tuple[float, float]] = {}   # --slot-xy N=x,y : 그 칸은 칸 찾기·보정 없이 이 놓는 위치(최종)를 그대로 쓴다 (사용자가 눈으로 확인한 위치)
SLOT_OVERRIDE: list[int] | None = None   # --slots 로 칸을 직접 지정 (예: 2,4,5). 재료 순서대로 그 칸에 넣는다 (이미 찬 칸은 건드리지 않는다)
FIXED_SLOT = {"blueberry": 3}   # 2026-12-02 사용자 지시: 꼬치 재료에 블루베리가 있으면 무조건 3번째 칸


def slot_plan(items: list[str], first: int) -> list[int]:
    """items 순서대로 넣을 칸 번호. 기본은 first 부터 차례로. 5개를 1번 칸부터 채울 때만 고정 칸(FIXED_SLOT)을 먼저 정하고
    나머지는 남은 칸을 작은 번호부터 채운다."""
    plan = list(range(first, first + len(items)))
    if first != 1 or len(items) != 5:
        return plan
    fixed = {i: FIXED_SLOT[it] for i, it in enumerate(items) if it in FIXED_SLOT}
    if not fixed or len(set(fixed.values())) != len(fixed):
        return plan
    rest = iter(n for n in range(1, 6) if n not in fixed.values())
    return [fixed[i] if i in fixed else next(rest) for i in range(len(items))]


def pick_flat(item: str) -> None:
    # 1) 위치: pick_item 계획만 (팔은 scan_workbox_r 에 있다. 움직이지 않음)
    code, out = stream([sys.executable, str(HERE / "pick_item.py"), item, f"--face-dir={FLAT_FACE_DIR_PLAN}"],
                       f"{item} 위치 찾기", HERE.parent)
    cx, cy = (float(v) for v in child_result(code, out, f"{item} 위치 찾기", "VISION_NOT_FOUND")["xy"])
    # 2) 방향: 첫 판단 rz 에서 정면을 본다. 규칙 재료는 첫 자세가 plain 이면 바로 쓰고(SKIP_CROSS_CHECK), 아니면 90° 돌린 rz 와
    #    두 자세를 비교해 정확히 하나만 민무늬일 때 쓴다.
    photo_b = None
    if item not in FC.RULE_ITEMS:
        rz_a, off_a, photo_a = orient(item, cx, cy, None)
        # 정면 판단 기준이 아직 없는 재료 (납작한 재료는 2026-12-01 모두 기준이 생겼다): orient_check 첫 판단을 따른다.
        # 2026-11-29 사용자: 일단 해 보고 틀리면 그 재료의 확인 사진을 모아 기준을 만든다.
        print(f"  {item}: 정면 판단 기준이 아직 없어 orient_check 첫 판단(rz {rz_a:.1f})을 따릅니다")
        runlog.vision("face", "no_rule", cause_code="FACE_NO_RULE", detail={"grip_rz": round(rz_a, 2), "photo": photo_a})
        v_a, v_b, rz_b, off_b = "plain", "pattern", None, None
    else:
        rz_a, off_a, photo_a, v_a = look(item, cx, cy, None)
        v_b, rz_b, off_b, photo_b = None, None, None, None
        if v_a == "plain" and SKIP_CROSS_CHECK:
            # 규칙이 있는 재료는 face_check 가 두 특징이 같은 답일 때만 plain 을 낸다. 첫 자세가 plain 이면 90° 확인을 생략한다
            # (2026-12-01 사용자 요청: 첫 판단이 맞았는데 매번 돌아 약 20초·불필요한 이동). 틀린 판단을 걸러 주던 교차 확인은 사라진다.
            # 끄려면 SKIP_CROSS_CHECK = False. plain 이 아니거나 unknown 이면 아래처럼 90° 돌린 자세로 교차 확인한다.
            print(f"  {item}: 첫 자세(rz {rz_a:.1f}) 정면 민무늬 → 90° 교차 확인 생략")
            v_b = "pattern"
    for cand in ([] if v_b else sorted((wrap(rz_a + 90.0), wrap(rz_a - 90.0)), key=lambda r: abs(wrap(r - BASE_RZ)))):
        try:
            rz_b, off_b, photo_b, v_b = look(item, cx, cy, cand)
        except Stop as e:
            # 닿지 않아 움직이지 않았을 때만 반대쪽으로 간다. 비상정지(MOTION_STOPPED) 등은 그대로 멈춘다
            # (전에는 어떤 실패든 반대쪽으로 다시 움직이려 했고, 원인 코드도 ORIENT_FAILED 로 바뀌었다).
            if e.code != "UNREACHABLE":
                raise
            print(f"  rz {cand:.1f} 확인 자세에 닿지 않음 → 반대쪽 90° 로")
            continue
        break
    if v_b is None:
        raise Stop(f"{item}: 90° 돌린 확인 자세에 갈 수 없습니다.", "ORIENT_FAILED")
    if (v_a, v_b) == ("plain", "pattern"):
        rz, off = rz_a, off_a
    elif (v_a, v_b) == ("pattern", "plain"):
        rz, off = rz_b, off_b
    elif (v_a, v_b) == ("unknown", "plain"):
        # 2026-12-02: 한쪽이 불확실(두 판단 기준이 엇갈림)이고 다른 쪽이 두 기준 모두 민무늬로 일치하면 그 쪽을 쓴다 (파인애플 rz -118.1 unknown, -28.1 plain).
        # 납작한 재료의 두 방향(90° 차이) 중 둘 다 민무늬일 수는 없다.
        print(f"  {item}: rz {rz_a:.1f} 는 불확실, rz {rz_b:.1f} 는 민무늬로 확실 → {rz_b:.1f} 를 씁니다")
        rz, off = rz_b, off_b
    elif (v_a, v_b) == ("plain", "unknown"):
        print(f"  {item}: rz {rz_b:.1f} 는 불확실, rz {rz_a:.1f} 는 민무늬로 확실 → {rz_a:.1f} 를 씁니다")
        rz, off = rz_a, off_a
    elif {v_a, v_b} == {"pattern", "unknown"} and item != "starfruit":
        # 2026-12-03: 파인애플 rz -83.9 무늬(두 기준 모두), -173.9 불확실(가로/세로는 민무늬, 테두리는 무늬) → 실제로 -173.9 가 민무늬였다.
        # 90° 차이 두 방향 중 하나는 민무늬이므로, 한쪽이 두 기준 모두 무늬면 다른 쪽을 쓴다. (스타푸르트는 무늬 판단이 틀린 적이 있어 빼고 아래 규칙으로)
        rz, off = (rz_b, off_b) if v_a == "pattern" else (rz_a, off_a)
        print(f"  {item}: 한쪽이 무늬로 확실하고 다른 쪽(rz {rz:.1f})이 불확실 → 그쪽을 씁니다")
    elif (v_a, v_b) == ("unknown", "unknown") and item != "starfruit" and photo_b is not None \
            and _aspect_pick(item, photo_a, photo_b) is not None:
        # 2026-12-03: 파인애플 rz -107.3 (가로세로 무늬 / 테두리 민무늬), 162.7 (가로세로 민무늬 / 테두리 무늬) → 실제 162.7 이 민무늬.
        # 오늘 납작한 재료 판단 15번에서 가로/세로 기준은 한 번도 틀리지 않았고, 엇갈릴 때 틀린 쪽은 늘 테두리 기준이었다.
        # 두 쪽의 가로/세로 판단이 서로 반대(한쪽 민무늬, 한쪽 무늬)일 때만 그것을 따른다.
        pick = _aspect_pick(item, photo_a, photo_b)
        rz, off = (rz_a, off_a) if pick == 0 else (rz_b, off_b)
        print(f"  {item}: 두 쪽 다 불확실이지만 가로/세로 기준으로 rz {rz:.1f} 쪽이 민무늬 → 그쪽을 씁니다")
        runlog.vision("face", "aspect_pick", detail={"grip_rz": round(rz, 2)})
    elif "plain" not in (v_a, v_b) and item == "starfruit" and photo_b is not None \
            and FC.star_pick_plain(photo_a, photo_b) is not None:
        # 2026-12-03: 90° 차이 두 방향 중 하나는 민무늬다. 한쪽 기준으로는 못 정해도 두 사진을 비교하면 정해진다
        # (별 모서리가 한쪽에만 보이거나, 앞 테두리 점이 한쪽이 확실히 많다). 대시보드 실행에서 세 번 이렇게 멈췄다.
        pick = FC.star_pick_plain(photo_a, photo_b)
        rz, off = (rz_a, off_a) if pick == 0 else (rz_b, off_b)
        print(f"  {item}: 판단이 ({v_a}, {v_b}) 지만 두 사진을 비교하면 rz {rz:.1f} 쪽이 민무늬 → 그쪽을 씁니다")
        runlog.vision("face", "star_corner", detail={"grip_rz": round(rz, 2)})
    else:
        raise Stop(f"{item}: 두 방향의 정면 판단이 ({v_a}, {v_b}) 라 어느 쪽이 민무늬인지 정할 수 없습니다.", "FACE_UNDECIDED")
    print(f"  잡을 방향: rz {rz:.1f} (정면 민무늬)")
    if off is None:
        raise Stop(f"{item}: 앞 테두리를 못 찾아 손가락 각도를 확인할 수 없습니다.", "ORIENT_EDGE_NOT_FOUND")
    if abs(off) > EDGE_TOL_DEG:
        # 앞 테두리 각도는 한 번 재면 몇 도씩 흔들린다 (2026-11-30 용과: +26.6° → 고쳐 돌린 뒤 -7.4°). 최대 EDGE_RETRIES 번까지 고쳐 돌린다.
        for attempt in range(1, EDGE_RETRIES + 1):
            print(f"  앞 테두리 차이 {off:+.1f}° → rz {rz + off:.1f} 로 다시 확인 ({attempt}/{EDGE_RETRIES})")
            rz, off, photo = orient(item, cx, cy, rz + off)
            if off is not None and abs(off) <= EDGE_TOL_DEG:
                break
            if off is None:
                break
        if off is None or abs(off) > EDGE_TOL_DEG:
            raise Stop(f"{item}: {EDGE_RETRIES}번 고쳐 돌려도 앞 테두리 차이가 {off}° 입니다 (허용 {EDGE_TOL_DEG}°).", "ORIENT_EDGE_OFF")
        if item in FC.RULE_ITEMS and face(item, photo, rz) != "plain":
            raise Stop(f"{item}: 각도를 고친 뒤 정면이 민무늬로 보이지 않습니다.", "FACE_UNDECIDED")
    # 3) hover (관찰 높이에서 바로) → 집기. 위치는 카메라 xy + 손목 카메라 보정 (pick_item 과 같다)
    dx, dy = P.tray_pick_offset()
    gx, gy, gz = cx + dx, cy + dy, P.FRUITS[item]["grasp_z"]
    print(f"  집기: 카메라 ({cx:.1f}, {cy:.1f}) + 보정 ({dx:+.0f}, {dy:+.0f}) → ({gx:.1f}, {gy:.1f}), z {gz}, rz {rz:.1f}")
    move_to(gx, gy, P.B.FLOOR_Z + P.HOVER_CLEAR, rz, "재료 위 hover", "approach")
    if HC.enabled():
        gx, gy = HC.adjust(item, gx, gy, rz, P.FRUITS[item]["height"])
    runlog.event("pick", result="ok", detail={"stage": "hover", "xy": [round(cx, 1), round(cy, 1)], "yaw": round(rz, 1),
                                              "grasp_z": gz, "target_xy": [round(gx, 1), round(gy, 1)]})
    out = tool(["tray_pick_tool", "grasp", f"--x={gx:.1f}", f"--y={gy:.1f}", f"--grasp-z={gz}", f"--yaw={rz:.2f}"],
               "집기", "grasp")
    if "집기 성공" not in out:
        runlog.event("pick", result="fail", cause_code="GRASP_UNCONFIRMED", detail={"stage": "grasp"})
        raise Stop(f"{item}: 집기 성공을 확인하지 못했습니다.", "GRASP_UNCONFIRMED")
    runlog.event("pick", result="ok", detail={"stage": "grasp", "xy": [round(gx, 1), round(gy, 1)], "yaw": round(rz, 1)})


def place_offset(slot: int) -> tuple[float, float]:
    """slot 번 칸의 위치 보정 (dx, dy) [mm]. FR5_KITBOX_PLACE_OFFSET 이 있으면 모든 칸에 그 값."""
    raw = os.environ.get("FR5_KITBOX_PLACE_OFFSET")
    if not raw:
        dx, dy = PLACE_OFFSETS.get(slot, (0.0, 0.0))
        ex, ey = SLOT_SHIFT.get(slot, (0.0, 0.0))
        return round(dx + PLACE_SHIFT[0] + ex, 1), round(dy + PLACE_SHIFT[1] + ey, 1)
    try:
        dx, dy = (float(v) for v in raw.split(","))
    except ValueError:
        raise Stop(f"FR5_KITBOX_PLACE_OFFSET='{raw}' 는 'dx,dy' 형식이 아닙니다.", "CONFIG_ERROR")
    return dx, dy


def hover_z(x: float, y: float) -> float | None:
    """칸 위 기다릴 높이: SLOT_HOVER_Z(150) 가 닿으면 그것, 아니면 place_item 후보(130, 110, 100) 중 닿는 가장 높은 것."""
    return PL.reach_height(x, y, PL.PLACE_RZ)


def place(item: str, slot: int, xy: tuple[float, float]) -> None:
    if slot in SLOT_FINAL:
        dx, dy = 0.0, 0.0
        x, y = SLOT_FINAL[slot]
        print(f"  {slot}번 칸 위치: 사용자 확인 위치 ({x:.1f}, {y:.1f}) 를 그대로 씁니다 (칸 찾기·보정 없음)")
        runlog.event("place", result="info", slot=slot, detail={"slot_final_xy": [x, y], "source": "slot-xy"})
    else:
        dx, dy = place_offset(slot)
        x, y = xy[0] + dx, xy[1] + dy
    if (dx or dy) and slot not in SLOT_FINAL:
        print(f"  칸 위치 보정 ({dx:+.1f}, {dy:+.1f}) mm ({slot}번 칸): ({xy[0]:.1f}, {xy[1]:.1f}) → ({x:.1f}, {y:.1f})")
        runlog.event("place", result="info", slot=slot, detail={"slot_xy": [round(xy[0], 1), round(xy[1], 1)],
                                                                "offset_mm": [dx, dy], "target_xy": [round(x, 1), round(y, 1)]})
    z = PL.place_z(item)
    # 칸 위 기다릴 높이: 높은 것부터 바로 가 본다. 닿지 않으면 nudge_tool 이 움직이지 않고 거절하므로 다음 높이로.
    # (미리 높이마다 확인하면 FR5 접속 약 4 초씩. 2026-11-29 1번 칸은 150 이 안 닿아 110)
    hz = None
    for cand in hover_z_candidates(item, slot):
        print(f"  {slot}번 칸 ({x:.1f}, {y:.1f}): z {cand:.0f} → z {z:.1f} 에서 놓기")
        try:
            move_to(x, y, cand, PL.PLACE_RZ, f"{slot}번 칸 위 z {cand:.0f}", "place", slot, min_z=PLACE_MIN_Z, max_travel=500)
        except Stop as e:
            if e.code != "UNREACHABLE":
                raise
            print(f"    z {cand:.0f} 에는 닿지 않음 → 더 낮은 높이로")
            continue
        hz = cand
        break
    if hz is None:
        raise Stop(f"{slot}번 칸 ({x:.1f}, {y:.1f}) 위에 닿는 높이가 없습니다 (rz {PL.PLACE_RZ}).", "UNREACHABLE")
    move_to(x, y, z, PL.PLACE_RZ, f"{slot}번 칸 놓는 높이", "place", slot, min_z=PLACE_MIN_Z, max_travel=100)
    tool(["gripper_tool", "move", "100", "--index", os.environ.get("FR5_GRIPPER_INDEX", "1")], "그리퍼 열기", "release", slot)
    move_to(x, y, hz, PL.PLACE_RZ, f"{slot}번 칸 위로 올리기", "release", slot, min_z=PLACE_MIN_Z, max_travel=100)
    goto(KIT_POSE, "move", slot)


# ---------------------------------------------------------------- 전체
def reachable_pose(x: float, y: float, z: float, rx: float, ry: float, rz: float) -> bool:
    """임의 자세 (x, y, z, rx, ry, rz) 에 지금 팔 모양으로 역운동학 해가 있는지 (움직이지 않음)."""
    return arm.reachable_pose(x, y, z, rx, ry, rz, min_z=0.0)


def card_tcp():
    xyz, rpy = TaughtPoses(VisionSettings.from_env().pose_file).tcp(CARD_POSE)
    return [float(v) for v in xyz], [float(v) for v in rpy]


def card_reader_ready(timeout_s: float = 5.0) -> str | None:
    """카드 인식 서비스가 떠 있으면 None, 아니면 이유. (움직이지 않음)"""
    try:
        import rclpy
        from std_srvs.srv import Trigger
        from glr_interfaces.msg import CardOrder  # noqa: F401
    except ImportError as e:
        return f"glr_interfaces 를 불러오지 못함 ({e}). source ros/install/setup.bash 를 했는지 확인"
    rclpy.init()
    node = rclpy.create_node("run_kitting_card_check")
    try:
        ok = node.create_client(Trigger, "/perception/read_card").wait_for_service(timeout_sec=timeout_s)
        return None if ok else "/perception/read_card 서비스가 없음 (card_reader_node 를 띄우고 ROS_DOMAIN_ID 를 맞출 것)"
    finally:
        node.destroy_node()
        rclpy.shutdown()


def read_card_order() -> dict:
    """/perception/read_card 를 부르고 발행되는 /perception/card_order (CardOrder) 를 읽는다. 팔은 card 자세에 있어야 한다."""
    why = card_reader_ready()
    if why:
        raise Stop(f"카드 인식 노드를 쓸 수 없습니다: {why}", "CARD_READER_UNAVAILABLE")
    import rclpy
    from std_srvs.srv import Trigger
    from glr_interfaces.msg import CardOrder
    rclpy.init()
    node = rclpy.create_node("run_kitting_card")
    got = {}
    node.create_subscription(CardOrder, "/perception/card_order", lambda m: got.setdefault("msg", m), 10)
    try:
        cli = node.create_client(Trigger, "/perception/read_card")
        cli.wait_for_service(timeout_sec=5.0)
        t0 = time.monotonic()
        fut = cli.call_async(Trigger.Request())
        done_at = None
        while time.monotonic() - t0 < CARD_READ_TIMEOUT_S:
            rclpy.spin_once(node, timeout_sec=0.1)
            if fut.done() and done_at is None:
                done_at = time.monotonic()
            if done_at is not None and ("msg" in got or time.monotonic() - done_at > 2.0):
                break
        if not fut.done():
            raise Stop(f"카드 인식 응답이 {CARD_READ_TIMEOUT_S:.0f} 초 안에 오지 않았습니다.", "CARD_READ_TIMEOUT")
        resp = fut.result()
        try:
            info = json.loads(resp.message)
        except ValueError:
            info = {"error": resp.message}
        m = got.get("msg")
        if m is not None:      # 사용자 요청: 커스텀 메시지(CardOrder)를 읽는다. 서비스 응답은 같은 내용의 예비
            info.update(card_id=m.card_id, skewer=int(m.skewer), fruits=list(m.fruits),
                        other_fruits=list(m.other_fruits), confidence=round(float(m.confidence), 3), method=m.method,
                        source="card_order_msg")
        if not resp.success or not info.get("fruits"):
            raise Stop(f"카드를 확정하지 못했습니다: {info.get('error', info)}", "CARD_NOT_READ")
        info.setdefault("source", "service_response")
        info["latency_s"] = round(time.monotonic() - t0, 2)
        return info
    finally:
        node.destroy_node()
        rclpy.shutdown()


def check_items(items: list[str], what: str) -> None:
    bad = [i for i in items if i not in P.FRUITS]
    if bad or len(items) != 5:
        raise Stop(f"{what} 재료가 키팅 표에 없거나 5개가 아닙니다: {items} (모르는 것 {bad})", "CARD_ITEMS_UNKNOWN")


def card_state_path() -> Path:
    return P.F.results_dir() / CARD_STATE_FILE


RESUMING = False          # --continue: 이어 하기 기록을 새로 만들지 않는다


def card_read_at() -> str | None:
    try:
        return json.loads(card_state_path().read_text()).get("read_at")
    except (OSError, ValueError):
        return None


def way_back_for_resume() -> None:
    """이어 하기 전에: 과일을 잡고 있으면 멈춘다 (시작 자세로 돌아오는 것은 start_position·recover 가 한다)."""
    act, pos = gripper_info()
    if act and pos < GRIPPER_OPEN_MIN:
        raise Stop(f"그리퍼가 닫혀 있습니다 ({pos} %). 과일을 손으로 빼서 작업박스에 두고 그리퍼를 연 뒤 다시 [재개] 하세요.", "RESUME_HOLDING")


def read_card_cycle(logdir: Path) -> dict:
    """card 자세 위 → card 자세 → 카드 읽기 → 위로 → scan_workbox_r. 결과를 card_state.json 에 남긴다."""
    xyz, rpy = card_tcp()
    print(f"[카드] card 자세 ({xyz[0]:.1f}, {xyz[1]:.1f}, z {xyz[2]:.1f}) rx {rpy[0]:.1f} ry {rpy[1]:.1f} rz {rpy[2]:.1f}")
    runlog.set_item(None)
    for z, what in ((CARD_ABOVE_Z, "card 자세 위"), (xyz[2], "card 자세")):
        if not reachable_pose(xyz[0], xyz[1], z, *rpy):
            raise Stop(f"{what} (z {z:.0f}) 에 지금 팔 모양으로 닿지 않습니다.", "UNREACHABLE")
        tool(["nudge_tool", "to", f"--ax={xyz[0]:.1f}", f"--ay={xyz[1]:.1f}", f"--az={z:.1f}", f"--arx={rpy[0]:.2f}",
              f"--ary={rpy[1]:.2f}", f"--arz={rpy[2]:.2f}", "--min-z=0", "--max-travel=600"], what, "card")
    time.sleep(1.0)
    t0 = time.monotonic()
    try:
        info = read_card_order()
    except Stop as e:
        runlog.vision("card", "not_read", latency_s=time.monotonic() - t0, cause_code=e.code, detail={"reason": str(e)})
        raise
    print(f"  카드 {info['card_id']} (꼬치 {info['skewer']}, 신뢰도 {info['confidence']}, {info['method']}, {info['source']})")
    print(f"  이번 꼬치: {', '.join(info['fruits'])}")
    print(f"  나중 꼬치: {', '.join(info['other_fruits'])}")
    runlog.vision("card", "read", score=info.get("confidence"), latency_s=time.monotonic() - t0,
                  detail={k: info.get(k) for k in ("card_id", "skewer", "fruits", "other_fruits", "method", "source")})
    check_items(info["fruits"], "이번 꼬치")
    state = {**{k: info.get(k) for k in ("card_id", "skewer", "fruits", "other_fruits", "confidence", "method")},
             "read_at": time.strftime("%Y-%m-%d %H:%M:%S"), "cycle1_done": False, "cycle2_done": False,
             "log_dir": str(logdir)}
    card_state_path().write_text(json.dumps(state, ensure_ascii=False, indent=1))
    tool(["nudge_tool", "to", f"--ax={xyz[0]:.1f}", f"--ay={xyz[1]:.1f}", f"--az={CARD_ABOVE_Z:.1f}", f"--arx={rpy[0]:.2f}",
          f"--ary={rpy[1]:.2f}", f"--arz={rpy[2]:.2f}", "--min-z=0", "--max-travel=300"], "card 자세 위로", "card")
    goto(WORK_POSE, "move")
    return state


def update_card_state(**kw) -> None:
    f = card_state_path()
    data = json.loads(f.read_text()) if f.exists() else {}
    data.update(kw)
    f.write_text(json.dumps(data, ensure_ascii=False, indent=1))


def wait_limo_return(logdir: Path, timeout_s: float) -> None:
    """scan_kitbox_r (빈손) 에서 키트박스를 계속 찍어, 빈 박스가 같은 자리에 WAIT_STABLE_N 번 연속 보이면 돌아온 것으로 본다.
    사이클 1 이 끝난 직후의 박스는 차 있으므로 '차 있는 칸 없음' 이 곧 박스가 바뀌었다는 뜻이다."""
    print(f"\n[대기] LIMO 가 빈 키트박스를 싣고 돌아오기를 기다립니다 (최대 {timeout_s / 60:.0f} 분, {WAIT_POLL_S:.0f} 초마다 확인)")
    runlog.event("wait", result="info", detail={"what": "LIMO 빈 키트박스", "timeout_s": timeout_s})
    t0, streak, last, seen_change = time.monotonic(), 0, None, False
    while time.monotonic() - t0 < timeout_s:
        fit, bad, full, _ = fit_once(logdir, quiet=True)
        empty = not bad and not full and sum(o is False for o in fit.occupied) >= 4
        if bad or not full:
            seen_change = True
        pos = np.array(fit.slots[0]) if not bad else None
        if empty and last is not None and np.linalg.norm(pos - last) <= WAIT_STABLE_MM:
            streak += 1
        else:
            streak = 1 if empty else 0
        last = pos if empty else None
        state = "빈 박스" if empty else "박스 안 보임/맞춤 불가" if bad else f"차 있는 칸 {full}"
        print(f"  {time.strftime('%H:%M:%S')} {state} (연속 {streak}/{WAIT_STABLE_N})")
        if empty and streak >= WAIT_STABLE_N and seen_change:
            time.sleep(WAIT_SETTLE_S)
            runlog.event("wait", result="ok", detail={"what": "LIMO 빈 키트박스", "waited_s": round(time.monotonic() - t0)})
            print("  빈 키트박스가 돌아왔습니다.")
            return
        time.sleep(WAIT_POLL_S)
    runlog.event("wait", result="fail", cause_code="LIMO_NOT_RETURNED", detail={"waited_s": round(timeout_s)})
    raise Stop(f"{timeout_s / 60:.0f} 분 안에 빈 키트박스가 돌아오지 않았습니다. 나중에 --cycle2 로 이어서 하세요.", "LIMO_NOT_RETURNED")


ESTOP_HIT = threading.Event()       # 대시보드 비상정지를 받았다
ESTOP_FIRST_WAIT_S = 1.5            # 시작할 때 래치된 비상정지 상태를 받기까지 기다리는 시간
ESTOP_CODE = "ESTOP_DASHBOARD"


def start_estop_watch(motion: ES.MotionFile) -> ES.EstopWatch | None:
    """대시보드 비상정지(/emergency_stop)를 받기 시작한다. 받으면: 요청 파일에 stop → 움직이던 C++ 도구가 StopMotion,
    새 동작은 보내지 않음 → 이 프로세스의 주 스레드를 끊어(KeyboardInterrupt) 정리 길로 끝낸다 (원인 코드 ESTOP_DASHBOARD).
    소프트웨어 정지다. 물리 비상정지 버튼이 우선이다."""
    def on_estop() -> None:
        motion.stop()
        ESTOP_HIT.set()
        print("\n[비상정지] 대시보드에서 비상정지를 눌렀습니다 → 움직이던 동작을 멈추고(StopMotion) 키팅을 끝냅니다.", flush=True)
        _thread.interrupt_main()
    watch = ES.EstopWatch(on_estop)
    if not watch.start():
        print(f"[주의] 대시보드 비상정지를 받을 수 없습니다 ({watch.error}). 물리 비상정지 버튼만 쓸 수 있습니다.")
        return None
    if watch.wait_first(ESTOP_FIRST_WAIT_S):
        print("대시보드 비상정지: 받는 중 (누르면 동작을 멈추고 키팅을 끝냅니다. 물리 버튼이 우선)")
    else:
        print("[주의] 대시보드 비상정지 상태를 받지 못했습니다 (메인 서버가 꺼져 있거나 도메인이 다름). "
              "지금은 물리 비상정지 버튼만 쓸 수 있습니다.")
    return watch


def estop_stop() -> Stop:
    """대시보드 비상정지로 끝날 때의 멈춤 (시작 전이면 걸려 있어서 시작하지 않은 것)."""
    return Stop("대시보드 비상정지로 멈췄습니다", ESTOP_CODE)


def operator_gate() -> OperatorGate:
    return OperatorGate(SE.receiver(), SE.emit)


def publish_workbox_scan() -> None:
    """scan_workbox_r 에서 작업박스를 스캔해 /perception/workbox_items 로 발행하게 한다 (publish_workbox 노드에 서비스 요청).
    Unity 가 작업박스 위에 재료를 놓는 용도라 팔 동작에는 필요 없다: 실패해도 키팅은 멈추지 않고 크게 알린다.
    결과가 발행될 때까지 기다린다 (찍는 동안 팔이 움직이면 위치가 틀어진다)."""
    print(f"  [작업박스 스캔] {WS.SERVICE} 요청 → {WS.TOPIC} 발행 대기")
    t0 = time.monotonic()
    try:
        data = WS.request_scan()
    except WS.ScanError as e:
        print(f"  [경고] 작업박스 재료 위치를 Unity 로 보내지 못했습니다: {e}\n         키팅은 계속합니다 (집기는 자기 스캔을 따로 합니다).")
        runlog.event("workbox_scan", result="fail", cause_code="WORKBOX_SCAN_FAILED", detail={"reason": str(e)})
        return
    print(f"  [작업박스 스캔] 발행됨: {WS.summary(data)}")
    runlog.vision("workbox", "published", latency_s=time.monotonic() - t0, detail={"count": data.get("count")})


def run_cycle(items: list[str], first: int, logdir: Path, step, at_kit: bool, title: str,
              gate: OperatorGate) -> None:
    """키트박스 칸 찾기 → 재료마다 집기·옮기기·넣기. 팔은 scan_kitbox_r 에서 끝난다."""
    last = max(SLOT_OVERRIDE) if SLOT_OVERRIDE else first + len(items) - 1
    if first == 1 and not SLOT_OVERRIDE:
        save_anchor(0, (0.0, 0.0), reset=True)     # 새 박스: 기준 없음
    print(f"\n[{title}] 칸 찾기: {KIT_POSE} (빈손)")
    if not at_kit:
        goto(KIT_POSE, "move")
    gripper_ready_empty_hand()
    plan = list(SLOT_OVERRIDE) if SLOT_OVERRIDE else slot_plan(items, first)
    if plan and all(n in SLOT_FINAL for n in plan):
        print(f"  [칸 찾기 건너뜀] 칸 {plan} 은 --slot-xy 로 위치를 정했습니다")
        slots = [SLOT_FINAL.get(k, (0.0, 0.0)) for k in range(1, 6)]
    else:
        slots = find_slots(logdir, True)
    step(stage="slots", slots=slots)
    if plan != list(range(first, first + len(items))):
        print(f"  칸 배정: " + ", ".join(f"{it}→{n}번" for it, n in zip(items, plan)))
    number = 2 if title == "나중 꼬치" else 1 if title.startswith("꼬치") else 0      # 0: 손으로 돌린 키팅은 이어 하기 기록이 없다
    record = PG.path_in(card_state_path().parent)
    if number and not RESUMING:
        PG.begin(record, number, items, plan, card_read_at(), time.time())
    for idx, (n, item) in enumerate(zip(plan, items)):
        if gate.checkpoint():      # 멈춰 있는 동안 박스가 밀렸을 수 있어 다시 찾는다 (팔은 빈손, scan_kitbox_r)
            if not near_pose(KIT_POSE):
                raise Stop(f"정지해 있는 동안 팔이 {KIT_POSE} 에서 벗어났습니다.", "ARM_MOVED_WHILE_PAUSED")
            slots = find_slots(logdir, True)
            step(stage="slots", slots=slots, after="pause")
        runlog.set_item(item)
        print(f"\n[{title} {n}/{last}] {item} → {n}번 칸")
        goto(WORK_POSE, "scan")
        pos = gripper_pos()
        if pos < GRIPPER_OPEN_MIN:
            runlog.event("gripper", result="fail", cause_code="GRIPPER_NOT_OPEN", detail={"gripper_pos": pos})
            raise Stop(f"집기 전 그리퍼가 열려 있지 않습니다 ({pos} %).", "GRIPPER_NOT_OPEN")
        print(f"  그리퍼 열림 확인: {pos} %")
        if idx == 0:      # 이 꼬치의 첫 재료 앞에서 한 번: 작업박스 재료 위치를 Unity 로 (꼬치마다 다시 = 남은 재료가 바뀜)
            publish_workbox_scan()
        if P.FRUITS[item].get("flat"):
            pick_flat(item)
        else:
            pick_ball(item)
        step(stage="picked", item=item, slot=n, title=title)
        goto(WORK_POSE, "carry")
        goto(KIT_POSE, "carry")
        place(item, n, slots[n - 1])
        save_anchor(n, slots[n - 1])
        step(stage="placed", item=item, slot=n, title=title)
        SE.emit("ITEM_PACKED", fruit=item, slot=n)   # 대시보드 키트박스: 실제로 넣은 칸 (꼬치 순서와 다르다)
        if number:
            PG.placed(record, item, time.time())
        print(f"  {item} → {n}번 칸 완료")
        if idx < len(items) - 1 and not all(m in SLOT_FINAL for m in plan[idx + 1:]):   # 빈손으로 scan_kitbox_r 에 돌아왔다 → 다시 찾는다 (이미 넣은 칸에 맞춰 보정)
            nxt = plan[idx + 1]
            print(f"  칸 위치 다시 찾기 ({KIT_POSE}, 빈손)")
            new = find_slots(logdir, True)
            moved = float(np.linalg.norm(np.array(new[nxt - 1]) - np.array(slots[nxt - 1])))
            print(f"  다음 칸({nxt}번) 위치 변화 {moved:.1f} mm")
            slots = new
            step(stage="slots", slots=slots, next_slot_moved_mm=round(moved, 1))
    runlog.set_item(None)
    if last == 5:
        SE.emit("KITTING_DONE")


def ask_stop_reason() -> None:
    """이동 중 멈춤(비상정지)이면 누른 사람에게 이유를 받아 실행 로그에 사람 메모로 남긴다.
    분석(요약기·LLM)은 사람 메모를 가장 강한 근거로 쓴다. 비상정지의 원인은 로그만으로는 알 수 없다
    (2026-11-29: 오렌지 민무늬 면을 잡으려 해서 멈춘 것을 Ollama 가 카메라 보정 문제로 확신했다)."""
    run = FR5_CURRENT()
    print("\n[비상정지] 이동 중에 멈췄습니다. 왜 멈추셨나요? (예: 민무늬 면을 잡으려 함, 칸 벽에 부딪힐 것 같음)")
    if sys.stdin.isatty():
        try:
            text = input("  이유 (Enter 로 건너뜀): ").strip()
        except EOFError:
            text = ""
        if text:
            fr5_run_safe("note", text, "--kind", "estop_reason", "--fail")
            print("  실행 로그에 남겼습니다.")
            return
    print("  나중에 남기려면: python3 -m analysis.fr5_run note \"<이유>\" --kind estop_reason --fail"
          + (f" --run {run}" if run else ""))


def FR5_CURRENT() -> str | None:
    f = REPO / "runs" / ".fr5_current"
    return f.read_text().strip() if f.exists() else None


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--items", default=DEFAULT_ITEMS, help="쉼표로 구분한 재료 순서 (n 번째 → n 번 칸)")
    ap.add_argument("--slots", default=None, help="재료를 넣을 칸 번호를 직접 지정 (쉼표로, 재료 순서대로). 예: --items lemon,starfruit,pineapple --slots 2,4,5")
    ap.add_argument("--slot-xy", action="append", default=[], metavar="N=x,y",
                    help="N번 칸의 놓는 위치를 직접 지정 (칸 찾기·보정 없이 그대로). 지정한 칸만 놓을 때는 칸 찾기도 건너뛴다. 예: --slot-xy 5=540.6,-537.8")
    ap.add_argument("--start-slot", type=int, default=1,
                    help="첫 재료를 넣을 칸 (이어서 할 때. 예: 1·2번이 이미 찼으면 3). 앞 칸들은 차 있어도 된다")
    ap.add_argument("--card", action="store_true", help="카드를 읽어 이번 꼬치 → (LIMO 돌아오면) 나중 꼬치")
    ap.add_argument("--cycle2", action="store_true", help="card_state.json 의 나중 꼬치 5개 (빈 박스가 돌아온 뒤)")
    ap.add_argument("--continue", dest="resume", action="store_true", help="멈춘 키팅을 남은 재료부터 (progress.json)")
    ap.add_argument("--max-items", type=int, default=0,
                    help="--card: 이번 꼬치에서 앞의 N개만 넣고 끝낸다 (처음 시험할 때. 0 = 전부). 나중 꼬치는 하지 않는다")
    ap.add_argument("--no-wait", action="store_true", help="--card: 이번 꼬치만 하고 끝낸다")
    ap.add_argument("--wait-timeout", type=float, default=1800.0, help="--card: LIMO 를 기다리는 최대 시간 [s]")
    ap.add_argument("--no-server", action="store_true", help="FR5 상주 서버 없이 도구가 매번 직접 접속한다 (시험·고장 찾기용, 느림)")
    ap.add_argument("--confirm-motion", action="store_true", help="로봇을 실제로 움직인다 (없으면 계획만)")
    ap.add_argument("--wait-start", action="store_true", help="대시보드의 시작 버튼을 받은 뒤에 움직인다")
    ap.add_argument("--start-timeout", type=float, default=600.0, help="--wait-start: 기다리는 최대 시간 [s]")
    ap.add_argument("--immediate-pause", action="store_true",
                    help="움직이는 중에도 대시보드 정지·재개를 따른다 (FR5 상주 서버 필요, 실물 확인 전 기능)")
    a = ap.parse_args()
    if a.card and a.cycle2:
        ap.error("--card 와 --cycle2 는 같이 쓰지 않는다")
    first = a.start_slot
    global SLOT_OVERRIDE
    for spec in a.slot_xy:
        try:
            k, xy = spec.split("=")
            SLOT_FINAL[int(k)] = tuple(float(v) for v in xy.split(","))[:2]
        except ValueError:
            ap.error(f"--slot-xy '{spec}' 는 N=x,y 형식이어야 합니다")
    if a.slots:
        SLOT_OVERRIDE = [int(v) for v in a.slots.split(",")]
        first = min(SLOT_OVERRIDE)
    global RESUMING
    resumed = None
    if a.resume:
        if a.card or a.cycle2 or a.slots:
            ap.error("--continue 는 --card, --cycle2, --slots 와 같이 쓰지 않는다")
        record = PG.path_in(card_state_path().parent)
        resumed = PG.load(record)
        why = PG.refusal(resumed, card_read_at(), time.time())
        if why:
            RR.emit({"ok": False, "code": "RESUME_UNAVAILABLE", "reason": why})
            print(f"[멈춤] {why}  (원인 코드 RESUME_UNAVAILABLE). 팔은 움직이지 않았습니다.")
            sys.exit(1)
        RESUMING = True
        left = PG.remaining(resumed)
        a.items = ",".join(item for item, _ in left)
        if resumed["placed"]:
            SLOT_OVERRIDE = [slot for _, slot in left]
            first = min(SLOT_OVERRIDE)
        print(f"이어 하기: 라운드 {resumed['round']}, 넣은 것 {resumed['placed']}, 남은 것 " + ", ".join(f"{i}→{n}번" for i, n in left))
    if a.cycle2:
        f = card_state_path()
        if not f.exists():
            ap.error(f"{f} 가 없습니다. 먼저 --card 로 카드를 읽으세요.")
        cs = json.loads(f.read_text())
        items = balls_first(list(cs.get("other_fruits") or []))
        print(f"카드 {cs.get('card_id')} 나중 꼬치 (읽은 때 {cs.get('read_at')}): {', '.join(items)}  (둥근 것 먼저)")
    elif a.card:
        items = []          # 카드를 읽은 뒤 정해진다
    else:
        items = [s.strip() for s in a.items.split(",") if s.strip()]
    unknown = [i for i in items if i not in P.FRUITS]
    if SLOT_OVERRIDE is not None and (len(SLOT_OVERRIDE) != len(items) or len(set(SLOT_OVERRIDE)) != len(SLOT_OVERRIDE)
                                      or any(not 1 <= n <= 5 for n in SLOT_OVERRIDE)):
        ap.error(f"--slots {a.slots} 는 재료 {len(items)}개와 같은 수의 서로 다른 1~5 번호여야 합니다")
    if not a.card and (unknown or not items or first < 1 or (SLOT_OVERRIDE is None and first + len(items) - 1 > 5)):
        ap.error(f"재료는 {sorted(P.FRUITS)} 중에서, 칸은 1~5 안 (모르는 것: {unknown}, 시작 칸 {first}, 재료 {len(items)}개)")
    if a.card and first != 1:
        ap.error("--card 는 빈 키트박스 1번 칸부터 한다")
    os.environ.pop("FR5_POSE_FILE", None)   # 상대 경로면 TaughtPoses 가 깨진다 (도구는 manipulator 폴더 기준 기본값을 쓴다)
    confirm = a.confirm_motion
    logdir = P.F.results_dir() / time.strftime("run_%Y%m%d_%H%M%S")
    logdir.mkdir(parents=True, exist_ok=True)
    log = {"items": items, "card": a.card, "cycle2": a.cycle2, "confirm_motion": confirm, "steps": [], "result": "running"}
    started = False
    watch = None
    # 실행기(process_launcher)에 넘기는 결과 한 줄 (run_result). 사람이 읽는 [멈춤] 줄도 그대로 찍는다.
    result: dict = {"ok": False, "code": "UNEXPECTED_EXIT", "reason": "run_kitting 이 결과 없이 끝났습니다"}
    switch = None
    # FR5 상주 서버: 접속 한 번으로 도구를 부른다 (2026-11-29). 2026-12-03 사용자 결정: 접속은 무조건 서버로 하고,
    # 실행이 끝나도 끄지 않는다 (끊는 것은 fr5_client.py stop). 켜지 못하면 도구마다 따로 접속하지 않고 움직이기 전에 멈춘다.
    # --no-server 는 시험·고장 찾기용 (FR5_NO_SERVER=1: 도구가 직접 접속).
    if a.no_server:
        os.environ["FR5_NO_SERVER"] = "1"
    server = None if a.no_server else FR.Server(logdir / "fr5_server.log")
    server_ok = True
    if server:
        print("FR5 서버 확인 중")
        server_ok = server.start()

    # Unity 로 키팅 진행을 알리는 토픽 (실제로 움직일 때만. 이어서 할 때 앞 칸은 이미 찬 것으로 센다). 실패해도 키팅은 계속한다.
    topics = KT.KittingTopics(enabled=confirm, prefilled=[] if (a.card or a.cycle2) else ([n for n in range(1, 6) if n not in SLOT_OVERRIDE] if SLOT_OVERRIDE else list(range(1, first))))

    def stop_run(e: BaseException) -> None:
        """멈춤 정리: [멈춤] 줄, 실행 로그 end fail, 결과 줄. 끝내 sys.exit(1)."""
        nonlocal result
        result = RR.failure(e)
        code, reason = result["code"], result["reason"]
        if not isinstance(e, (Stop, SystemExit)):
            traceback.print_exc()
        log["result"] = f"stopped: {reason}"
        print(f"\n[멈춤] {reason}  (원인 코드 {code}). 팔은 지금 자리에 있습니다.")
        if started:
            runlog.event("kitting", result="fail", cause_code=code, detail={"reason": reason})
            if code == "MOTION_STOPPED":
                ask_stop_reason()
            fr5_run_safe("end", "fail", "--cause", code, "--reason", reason)
        sys.exit(1)

    def step(**kw):
        log["steps"].append({"t": time.strftime("%H:%M:%S"), **kw})
        (logdir / "log.json").write_text(json.dumps(log, ensure_ascii=False, indent=1, default=float))
        if kw.get("stage") == "picked":
            topics.picked(kw["item"], kw.get("slot"), kw.get("title", ""))
        elif kw.get("stage") == "placed":
            topics.placed(kw["item"], kw["slot"], kw.get("title", ""))

    try:
        if not server_ok:
            raise Stop(f"FR5 서버를 켜지 못해 움직이지 않습니다 (FR5 접속 실패일 수 있음. 기록 {FR.log_path()}).", "CONNECT_FAIL")
        if resumed and confirm:
            way_back_for_resume()
        at_kit, at_work, recovery = start_position()
        if not (at_kit or at_work or recovery):
            raise Stop(NOT_AT_START, "ARM_NOT_AT_START")
        print("계획:")
        if recovery:
            print(f"  시작 전: {describe_recovery(recovery)}")
        if a.card:
            xyz, rpy = card_tcp()
            print(f"  0. 카드 읽기: card 자세 위 z {CARD_ABOVE_Z:.0f} → card 자세 z {xyz[2]:.1f} → /perception/card_order")
            print("  1. 이번 꼬치 5개 → 키트박스 1~5번 칸")
            print("  2. " + ("끝 (--no-wait)" if a.no_wait else
                           f"LIMO 가 빈 키트박스로 돌아오기를 기다림 (최대 {a.wait_timeout / 60:.0f} 분) → 나중 꼬치 5개 → 1~5번 칸"))
        plan_slots = (list(SLOT_OVERRIDE) if SLOT_OVERRIDE else slot_plan(items, first)) if items else []
        for k, item in enumerate(items):
            n = plan_slots[k] if k < len(plan_slots) else first + k      # 실제로 넣을 칸 (블루베리는 3번 등, --slots 도 반영)
            kind = ("납작 (두 방향 정면 확인)" if item in FC.RULE_ITEMS else "납작 (정면 기준 없음: 첫 판단)") \
                if P.FRUITS[item].get("flat") else "공 모양"
            print(f"  {k + 1}. {item:10s} {kind:24s} → {n}번 칸, 놓는 TCP z {PL.place_z(item):.1f}")
        act, pos = gripper_info()
        print(f"그리퍼 지금: {'켜짐' if act else '꺼짐 (실행 시작 때 빈손으로 켬)'}, 위치 {pos} % (집기 전에 {GRIPPER_OPEN_MIN} % 이상이어야 함)")

        if not confirm:
            if a.card:
                why = card_reader_ready()
                print("카드 인식 노드: " + ("준비됨" if why is None else f"[문제] {why}"))
                if at_work:
                    for z in (CARD_ABOVE_Z, xyz[2]):
                        print(f"  card 자세 z {z:.1f}: {'닿음' if reachable_pose(xyz[0], xyz[1], z, *rpy) else '닿지 않음'} "
                              "(지금 팔 모양 기준)")
            if at_kit:
                print(f"[칸 찾기] {KIT_POSE} 에서 찍습니다 (움직이지 않음)")
                slots = find_slots(logdir, False)
                for n, item in enumerate(items or [None] * 5, first):
                    dx, dy = place_offset(n)
                    x, y = slots[n - 1][0] + dx, slots[n - 1][1] + dy
                    hz = hover_z(x, y)
                    zp = PL.place_z(item) if item else PL.PLACE_Z
                    ok_place = P.reachable(x, y, zp, PL.PLACE_RZ)
                    print(f"  {n}번 칸 ({x:.1f}, {y:.1f}): 기다릴 높이 {'닿지 않음' if hz is None else f'z {hz:.0f}'}, "
                          f"놓는 z {zp:.1f} {'닿음' if ok_place else '닿지 않음'}")
                step(stage="plan", slots=slots)
            else:
                print(f"(계획만: 팔이 {KIT_POSE} 에 있으면 칸 찾기까지 해 봅니다)")
            log["result"] = "plan_only"
            result = {"ok": True, "mode": "plan"}
            print(f"계획만 끝. 실제로 하려면 --confirm-motion. 기록: {logdir}")
            return

        if a.card:
            # 카드는 팔을 card 자세까지 옮긴 뒤에 읽는다. 인식 노드가 없으면 다 움직인 뒤에야 멈추므로 움직이기 전에 본다
            # (2026-12-02: 실행기 셸에 ros/install 을 불러오지 않아 경유 경로·card 자세까지 간 뒤 CARD_READER_UNAVAILABLE).
            why = card_reader_ready()
            if why is not None:
                raise Stop(f"카드 인식 노드를 쓸 수 없어 움직이기 전에 멈춥니다: {why}", "CARD_READER_UNAVAILABLE")
            print("카드 인식 노드: 준비됨")
        what = "카드 키팅" if a.card else "키팅 나중 꼬치 (--cycle2)" if a.cycle2 else "키팅"
        SE.start()
        # FR5 동작 요청 파일: 대시보드 비상정지가 stop 을 쓰면 움직이던 C++ 도구가 멈춘다 (즉시 일시정지도 같은 파일을 쓴다)
        motion = ES.MotionFile((logdir / "pause").resolve())
        motion.prepare()
        os.environ["FR5_PAUSE_FILE"] = str(motion.path)
        os.environ["FR5_PAUSE_OWNER"] = str(os.getpid())   # 이 프로세스가 죽으면 도구가 pause 에 묶이지 않고 멈춘다 (fr5_server 상주)
        watch = start_estop_watch(motion)
        gate = operator_gate()
        if a.wait_start:
            if not gate.available:
                raise Stop("대시보드 명령을 받을 수 없어 시작을 기다릴 수 없습니다.", "NO_COMMAND_CHANNEL")
            print(f"\n대시보드의 시작 버튼을 기다립니다 (최대 {a.start_timeout / 60:.0f} 분). 비상정지 버튼을 들고 계세요.")
            if not gate.wait_start(a.start_timeout):
                raise Stop("시작 명령이 오지 않았습니다.", "START_TIMEOUT")
            # 기다리는 동안 사람이 팔을 옮겼을 수 있다.
            at_kit, at_work, recovery = start_position()
            if not (at_kit or at_work or recovery):
                raise Stop(NOT_AT_START, "ARM_NOT_AT_START")
        if a.immediate_pause:
            if not os.environ.get("FR5_SERVER_SOCK"):
                raise Stop("즉시 정지는 FR5 상주 서버가 있어야 합니다 (--no-server 없이).", "PAUSE_NEEDS_SERVER")
            if SE.receiver() is None:
                raise Stop("대시보드 명령을 받을 수 없어 즉시 정지를 켤 수 없습니다.", "NO_COMMAND_CHANNEL")
            switch = gate = PauseSwitch(motion, SE.receiver(), SE.emit)
            switch.start()
        fr5_run("start", "kitting", "--auto", "--note", f"자동 {what} run_kitting" + (f": {' → '.join(items)}" if items else ""))
        started = True
        if resumed:                  # 대시보드가 리셋됐어도 지금까지 넣은 칸이 다시 보이게 한다
            SE.set_round(resumed["round"])
            if not resumed["placed"] and resumed["round"] == 1:
                SE.emit("OPERATOR_START")
            for item, slot in PG.done_slots(resumed):
                SE.emit("ITEM_PACKED", fruit=item, slot=slot)
        elif a.cycle2:
            SE.set_round(2)          # 이어서 하는 것이라 시작 사건은 보내지 않는다
        else:
            SE.emit("OPERATOR_START")
        if recovery:
            at_kit, at_work = recover(recovery)
        done_items = []
        if a.card:
            PG.clear(PG.path_in(card_state_path().parent))      # 새 카드: 옛 이어 하기 기록은 버린다
            if at_kit:
                goto(WORK_POSE, "move")
            cs = read_card_cycle(logdir)
            step(stage="card", **{k: cs.get(k) for k in ("card_id", "skewer", "fruits", "other_fruits")})
            SE.emit("CARD_PARSED", card_id=cs.get("card_id"))   # 대시보드 주문 카드 (카드 토픽은 서버 도메인에 없다)
            ordered = balls_first(cs["fruits"])
            print(f"  하는 순서(둥근 것 먼저): {', '.join(ordered)}  (카드 순서: {', '.join(cs['fruits'])})")
            items = ordered[:a.max_items] if a.max_items > 0 else ordered
            if a.max_items > 0:
                print(f"  --max-items {a.max_items}: 이번 꼬치 {len(ordered)}개 중 앞 {len(items)}개만 하고 끝낸다 ({', '.join(items)})")
            run_cycle(items, 1, logdir, step, False, f"꼬치 {cs['skewer']}", gate)
            update_card_state(cycle1_done=True)
            done_items += items
            if not a.no_wait and not a.max_items:
                later = balls_first(cs["other_fruits"])
                check_items(later, "나중 꼬치")
                wait_limo_return(logdir, a.wait_timeout)
                SE.set_round(2)
                run_cycle(later, 1, logdir, step, True, "나중 꼬치", gate)
                update_card_state(cycle2_done=True)
                done_items += later
        else:
            second = a.cycle2 or bool(resumed and resumed["round"] == 2)
            title = "나중 꼬치" if second else "꼬치 1" if resumed else "키팅"
            run_cycle(items, first, logdir, step, at_kit, title, gate)
            if second:
                update_card_state(cycle2_done=True)
            elif resumed:
                update_card_state(cycle1_done=True)
            done_items += items

        log["result"] = "done"
        result = {"ok": True, "mode": "done", "items": done_items}
        fr5_run_safe("end", "done", "--reason", f"자동 {what} {len(done_items)}개 완료: " + ", ".join(done_items))
        print(f"\n완료: {len(done_items)}개를 넣었습니다. 기록: {logdir}")
    except KeyboardInterrupt:
        if ESTOP_HIT.is_set():      # 대시보드 비상정지가 주 스레드를 끊었다 → 멈춤으로 정리한다
            stop_run(estop_stop())
        log["result"] = "interrupted"
        result = {"ok": False, "code": "INTERRUPTED", "reason": "사람이 Ctrl+C 로 중단"}
        print("\n[중단] Ctrl+C. 하위 도구가 움직이던 중이면 그 동작은 끝까지 갈 수 있습니다 — 비상정지를 쓰세요.")
        if started:
            fr5_run_safe("end", "aborted", "--reason", "사람이 Ctrl+C 로 중단")
        sys.exit(130)
    except BaseException as e:  # noqa: BLE001  Stop 이 아닌 멈춤(SystemExit, 예상 못 한 오류)도 같은 길로 정리한다
        if isinstance(e, SystemExit) and e.code in (0, None):
            raise
        stop_run(estop_stop() if ESTOP_HIT.is_set() else e)   # 비상정지로 도구가 멈춰 실패한 것도 비상정지로 남긴다
    finally:
        try:
            if watch:
                watch.close()
            if switch:              # 멈춰 있던 동작이 이어지지 않게 stop 을 쓴 뒤에 알림과 서버를 닫는다
                switch.close()
            os.environ.pop("FR5_PAUSE_FILE", None)
            os.environ.pop("FR5_PAUSE_OWNER", None)
            SE.stop()
            if server:
                server.stop()       # 접속은 유지한다 (서버를 끄지 않음)
            topics.close()
            step(stage="end", result=log["result"])
        finally:
            RR.emit(result)         # 정리가 실패해도 결과 줄은 남긴다 (맨 마지막 줄)


if __name__ == "__main__":
    main()
