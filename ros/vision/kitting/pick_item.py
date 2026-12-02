#!/usr/bin/env python3
"""작업박스에서 재료 하나를 찾아, 다가가며 다시 찾고, 집어서 hover 높이까지 든다 (키팅 1단계: 공 모양 재료).

흐름 (기본은 1 → 3. 2 는 --look 으로만):
  1. scan: scan_workbox_r (5번 팔 모양) 로 가서 찍고, box_correct 로 카메라 기울기·높이를 바닥으로 바로잡은 뒤 find_items 로 재료를 찾는다.
     (박스 벽 맞춤은 --walls 로만. 2026-11-26 실제 집기 5번: 바닥만 오차 x +3~9 mm 였는데 벽을 쓰면 +16~27 mm.
      박스가 기준 사진 뒤에 밀린 것으로 보인다. 그래서 놓은 자리 정답 4곳으로 handeye.json 을 다시 풀었다.)
     같은 종류가 여럿이면 색이 확실하고(ok) 구멍이 위인 것 중 팔이 닿기 쉬운 것(y 가 작은 것: 베이스 관절 한계에서 먼 쪽).
     색이 애매해도 1등이 목표이고 2등과 충분히 떨어지면(unsure) 후보로 둔다. 확실한 것이 있으면 그것 먼저.
  2. 관찰 (--look, 실험): 재료가 화면 아래 가운데(LOOK_PX)에 오도록 그리퍼를 비켜 세운 자세(TCP z LOOK_Z, 수직)로 가서 다시 찍는다.
     카메라는 scan 에서 바로잡은 손-눈 + 바닥 보정만 쓴다 (가까이서는 벽이 조금만 보여 벽 맞춤이 틀린다).
     예상 위치 SEARCH_MM 안의 덩어리 중 가장 가까운 것을 목표로 하고, 위치가 TOL_MM 안으로 수렴할 때까지 최대 MAX_LOOKS 번.
     2026-11-26 사진 시험: scan 보정만으로 포도 오차 0.6~3.2 mm (하루 사이 카메라가 돈 사진 포함)인데, 그 손-눈을
     관찰 자세로 가져가면 13.5 mm 로 오히려 나빠졌다 (한 시점에서 회전·위치 오차가 서로 바뀌어 맞춰지기 때문).
     그래서 기본은 scan 위치로 바로 집고, 관찰은 가려진 재료 확인 등이 필요할 때만 쓴다.
  3. 집기: tray_pick_tool approach (hover) → grasp (재료별 잡는 높이). 성공하면 잡은 채 hover 높이에 멈춘다.

위치는 깊이가 아니라 구멍 픽셀의 시선이 "바닥 + 재료 높이(규격표)" 평면과 만나는 점으로 구한다.
  (2026-11-26: 비스듬한 시선에서 깊이로 잰 윗면이 6 mm 낮게 나와 x 가 11 mm 밀렸다.)

실행 (realsense2_camera 노드가 켜져 있고, ros/manipulator/.env 를 불러온 셸):
  python3 kitting/pick_item.py grape                    # 계획만: 팔이 scan_workbox_r 에 있어야 함. 움직이지 않음
  python3 kitting/pick_item.py grape --confirm-motion   # 실제로 집는다
  python3 kitting/pick_item.py grape --confirm-motion --allow-flip   # 팔이 2번 모양이면 5번으로 크게 돌린 뒤 집는다
기록: results/kitting/pick_<시각>_<재료>/ (단계별 사진·보정량·위치, log.json)
     FR5 실행 로그가 켜져 있으면(python3 -m analysis.fr5_run start kitting) 인식 결과는 vision.jsonl,
     멈춘 이유는 events.jsonl 에도 남기고, C++ 도구에 단계 이름(GLR_STEP)과 재료(GLR_ITEM)를 넘긴다.
"""
import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
VISION = HERE.parent
TOOLS = VISION.parent / "manipulator" / "build"
sys.path.insert(0, str(VISION))
sys.path.insert(0, str(HERE))

import box_correct as B  # noqa: E402
import fr5_client  # noqa: E402  (상주 서버가 켜져 있으면 그쪽으로, 아니면 도구를 따로 실행)
import runlog  # noqa: E402
import hover_check  # noqa: E402  (hover 에서 화면으로 위치 확인)
import find_items as F  # noqa: E402
from handeye import HandEye, rpy_to_matrix  # noqa: E402
from settings import VisionSettings  # noqa: E402
from taught_poses import TaughtPoses  # noqa: E402

# 재료별 높이(규격표 docs/kitbox/구격.png, 폭 x 높이 cm)와 잡는 TCP z. 2026-11-26 블루베리·포도로 실제 확인.
FRUITS = {
    "blueberry": {"height": 27.0, "grasp_z": -61.0},   # 3.2 x 2.7. 11-27·11-28 사용자 요청으로 −66 에서 5 mm 덜 내려 −61 (76%)
    "grape": {"height": 33.0, "grasp_z": -58.0},       # 3.4 x 3.3, 확인
    "strawberry": {"height": 32.0, "grasp_z": -63.0},  # 3.4 x 3.2. 12-01 z -58 은 70 % 로 닫혀 들어 올릴 때 놓침(2번), -66·-63 은 75~76 % 로 성공 → -63
    "watermelon": {"height": 32.0, "grasp_z": -58.0},  # 3.3 x 3.2, 확인
    # 납작한 재료 (flat): 무늬 면 두 개를 잡아야 한다 → 그리퍼 방향을 재료 방향에 맞춘다 (--face-dir).
    "pineapple": {"height": 25.0, "grasp_z": -60.0, "flat": True},   # 3.4 x 2.5, 확인 (그리퍼 58%)
    "orange": {"height": 22.0, "grasp_z": -60.0, "flat": True},      # 3.6 x 2.2 반원, 확인 (59%)
    "dragonfruit": {"height": 30.0, "grasp_z": -58.0, "flat": True}, # 3 x 3 정사각형, 확인 (59%)
    "lemon": {"height": 32.0, "grasp_z": -58.0, "flat": True},       # 3.2 x 3.2 원판, 확인 (60%)
    "kiwi": {"height": 30.0, "grasp_z": -58.0, "flat": True},        # 3.3 x 3 삼각형, 확인 (58%)
    "starfruit": {"height": 35.0, "grasp_z": -58.0, "flat": True},   # 3.5 x 3.5 별, 확인 (60%)
}
# scan 자세의 기본 rz(-109.29)에서 손가락이 닫히는 방향 [로봇 좌표 deg, 180° 주기] = rz + 180.
# 2026-11-26 근접 사진 6장의 무늬 면 법선 실측 68~71° 로 확인 (전에는 "대략 y"라 보고 90 으로 뒀다).
GRIP_AXIS_AT_DEFAULT = -109.29 + 180.0
# 작업박스는 2번 팔 모양(J1 ≈ 171°)의 J1 한계(+175°) 바로 앞에 있어 +y 쪽이 닿지 않는다.
# 거울 모양인 5번(J1 ≈ -5~16°)은 박스 전체·키트박스에 닿는다 (2026-11-26 역운동학 8가지 모양 계산).
# scan_workbox_r 은 scan_workbox 와 TCP 가 같고 팔 모양만 5번이라 손-눈 보정을 그대로 쓴다.
SCAN_POSE = "scan_workbox_r"
FLIP_FROM = "scan_workbox"      # 팔 모양을 바꾸는 회전은 여기서 출발한다
FLIP_J1_DEG = 60.0            # scan 자세로 갈 때 J1 이 이보다 많이 돌면 팔 모양이 바뀌는 큰 회전이다 (--allow-flip 필요)
VERTICAL_RX = -179.9          # tray_pick_tool 과 같다
HOVER_CLEAR = 90.0            # tray_pick_tool 기본값 (hover z = 바닥 + 90)
LOOK_Z = 40.0                 # 관찰 자세 TCP z. 재료까지 약 19 cm
LOOK_PX = (960.0, 780.0)      # 관찰 때 재료가 오게 할 화면 위치 (카메라가 앞쪽을 비스듬히 보므로 아래 가운데)
SEARCH_MM = 40.0              # 관찰 사진에서 예상 위치 이 안의 덩어리만 목표로 본다
TOL_MM = 3.0
MAX_LOOKS = 3
MAX_JUMP_MM = 30.0            # scan 위치에서 이보다 멀리 바뀌면 다른 재료를 본 것으로 보고 멈춘다
SCAN_TOL_MM = 5.0             # 계획만 모드에서 팔이 scan_workbox 에 있는지 볼 때


def tray_pick_offset() -> np.ndarray:
    """카메라로 찾은 집기 위치에 더할 보정 (x, y) [mm]. 환경 변수 FR5_TRAY_PICK_OFFSET="dx,dy" (기본 -10,3).
    2026-11-28: 손목 카메라 위치가 바뀌어 hover 에서 사람이 매번 고쳤다 (포도 −7/0, 블루베리 −15/0, 오렌지 −10/+3,
    딸기 −10/0, 딸기 −10/+10 → 평균 −10, +3). 손-눈 보정을 다시 하면 "0,0" 으로 돌린다."""
    import os
    raw = os.environ.get("FR5_TRAY_PICK_OFFSET", "-10,3")
    try:
        dx, dy = (float(v) for v in raw.split(","))
    except ValueError:
        raise Stop(f"FR5_TRAY_PICK_OFFSET='{raw}' 는 'dx,dy' 형식이 아닙니다.", "CONFIG_ERROR")
    return np.array([dx, dy])


class Stop(Exception):
    """멈춤. code 는 실행 로그의 원인 코드다 (AI 분석이 읽는다)."""

    def __init__(self, msg: str, code: str = "PICK_STOPPED"):
        super().__init__(msg)
        self.code = code


# ---------------------------------------------------------------- 팔 (C++ 도구 호출)
def ik_refused(out: str) -> bool:
    """도구가 역운동학 해가 없어 움직이지 않고 거절했는지. 정확한 거절 문구만 본다
    (nudge_tool 은 성공할 때도 "역운동학 해: 있음" 을 찍으므로 "역운동학 해" 만 보면 비상정지 같은 실패도 여기에 걸린다).
    motion_controller: "목표 위치에 역운동학 해가 없습니다 ... 움직이지 않았습니다"
    tray_pick_tool:    "목표 위에 수직 자세로 닿지 않습니다 (역운동학 해 없음). 움직이지 않았습니다." """
    return ("역운동학 해가 없습니다" in out or "역운동학 해 없음" in out) and "움직이지 않았습니다" in out


def motion_stopped(out: str) -> bool:
    """이동이 끝나기 전에 멈췄는지 (SDK MoveJ/MoveL 반환 185·186). 2026-11-28·29 에는 모두 사람이 비상정지를 누른 경우였다."""
    return re.search(r"반환 코드 18[56]\b", out) is not None


def run_tool(args, what: str, confirm: bool, step: str | None = None) -> str:
    """C++ 도구 실행. step 은 실행 로그의 단계 이름이다 (C++ 도구가 GLR_STEP 으로 받아 이동·그리퍼 기록에 붙인다)."""
    cmd = [str(TOOLS / args[0])] + args[1:] + (["--confirm-motion"] if confirm else [])
    print(f"  $ {' '.join(cmd[0:1]).split('/')[-1]} {' '.join(cmd[1:])}")
    env = runlog.env(step)
    for attempt in range(3):
        r = fr5_client.run([args[0]] + cmd[1:], env=env)   # 따로 실행할 때 cwd 는 manipulator (taught_poses.csv 기준)
        out = r.stdout + r.stderr
        # FR5 연결이 가끔 끊긴다 (2026-11-26 하루 3번, RPC=-2). 움직이기 전에 연결부터 실패했을 때만 다시 시도한다.
        if r.returncode != 0 and "로봇 연결 실패" in out and "[이동]" not in out and attempt < 2:
            print("    (연결 실패, 2 초 뒤 다시 시도)")
            runlog.event(step or "move", result="retry", cause_code="CONNECT_FAIL",
                         detail={"cmd": args[0], "what": what, "attempt": attempt + 1})
            time.sleep(2.0)
            continue
        break
    for line in out.splitlines():
        if any(s in line for s in ("[이동]", "[오류]", "[실패]", "집기 성공", "도착", "그리퍼 위치")):
            print("    " + line)
    if r.returncode != 0:
        # 도구가 스스로 거절한 경우(역운동학 해 없음 등)는 C++ 이동 기록에 남지 않으므로 여기서 남긴다.
        errors = [ln.strip() for ln in out.splitlines() if "[오류]" in ln or "[실패]" in ln][-5:]
        # 이동 도구는 움직이기 전에 역운동학을 확인하고 닿지 않으면 움직이지 않고 거절한다 → 원인 코드 UNREACHABLE.
        # (그래서 Python 에서 미리 reachable() 로 확인하지 않는다. 확인 한 번이 FR5 접속 약 4 초. 2026-11-29)
        code = "UNREACHABLE" if ik_refused(out) else "MOTION_STOPPED" if motion_stopped(out) else "TOOL_FAILED"
        runlog.event(step or "move", result="fail", cause_code=code,
                     detail={"cmd": " ".join([args[0]] + args[1:]), "what": what, "exit_code": r.returncode,
                             "errors": errors, "moved": code != "UNREACHABLE"})
        raise Stop(f"{what} 실패 (종료 코드 {r.returncode})" + (": 닿지 않음 (움직이지 않음)" if code == "UNREACHABLE" else ""),
                   code)
    return out


def read_tcp(tries: int = 3):
    """FR5 연결이 가끔 끊긴다 (2026-11-26: RPC=-2). 1 초 간격으로 다시 시도한다."""
    for i in range(tries):
        out = fr5_client.run(["pose_tool", "show"]).stdout
        m1 = re.search(r"TCP 위치 \[mm\]: x (\S+), y (\S+), z (\S+)", out)
        m2 = re.search(r"TCP 자세 \[deg\]: rx (\S+), ry (\S+), rz (\S+)", out)
        if m1 and m2:
            return [float(v) for v in m1.groups()], [float(v) for v in m2.groups()]
        time.sleep(1.0)
    raise Stop("TCP 를 읽지 못했습니다 (pose_tool show). FR5 연결과 .env 를 확인하세요.", "RPC_READ_FAIL")


def read_joints(tries: int = 3):
    for i in range(tries):
        out = fr5_client.run(["pose_tool", "show"]).stdout
        m = re.search(r"관절 \[deg\]\s*:\s*(\S+)\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)", out)
        if m:
            return [float(v) for v in m.groups()]
        time.sleep(1.0)
    raise Stop("관절 각도를 읽지 못했습니다 (pose_tool show). FR5 연결과 .env 를 확인하세요.", "RPC_READ_FAIL")


def reachable(x: float, y: float, z: float, yaw: float) -> bool:
    """수직 그리퍼로 (x, y, z, rz=yaw) 에 역운동학 해가 있는지 (움직이지 않는 계산만). 연결 실패는 다시 시도."""
    cmd = [str(TOOLS / "nudge_tool"), "to", f"--ax={x:.1f}", f"--ay={y:.1f}", f"--az={z:.1f}", f"--arx={VERTICAL_RX}",
           "--ary=0", f"--arz={yaw:.2f}", f"--min-z={B.FLOOR_Z + 2:.0f}", "--max-travel=1000"]
    for _ in range(3):
        out = fr5_client.run(["nudge_tool"] + cmd[1:])
        text = out.stdout + out.stderr
        if "역운동학 해: 있음" in text:
            return True
        if "역운동학 해: 없음" in text:
            return False
        time.sleep(1.0)
    raise Stop("역운동학 확인 중 FR5 연결 실패", "RPC_READ_FAIL")


def choose_yaw(x: float, y: float, grasp_z: float, default: float, flat: bool = False):
    """공 모양은 어느 방향으로 잡아도 되므로, 기본 rz 로 닿지 않으면 기본값에 가까운 순서로 15° 씩 바꿔 본다.
    (2026-11-26: 딸기 (650, 47.5) 는 rz -109 로는 베이스 관절 한계에 걸리고 -45~30° 에서 닿음)"""
    hover_z = B.FLOOR_Z + HOVER_CLEAR
    if flat:    # 납작한 재료는 손가락 방향이 정해져 있다. 180° 돌린 것만 같은 잡기다.
        cands = [default, default + 180.0]
    else:
        cands = [default] + [default + s * d for d in range(15, 181, 15) for s in (1, -1)]
    for yaw in cands:
        yaw = (yaw + 180.0) % 360.0 - 180.0
        if reachable(x, y, hover_z, yaw) and reachable(x, y, grasp_z, yaw):
            return yaw
    return None


def capture(tag: str, logdir: Path, settle_s: float = 1.0, frames: int = 15):
    """팔이 멈춘 뒤 들어온 프레임만 쓴다 (멈추고 settle_s 기다린 뒤 깊이 frames 장 중앙값).
    깊이를 쓰지 않는 곳(키트박스 칸 찾기)은 frames 를 줄인다 (6 fps 라 15 장이면 약 3 초)."""
    time.sleep(settle_s)
    xyz, rpy = read_tcp()
    color, depth = F.grab(frames)
    # source_wh: 카메라가 보낸 원래 크기. color/depth 는 1920x1080 으로 키운 것일 수 있다 (find_items.to_working_size).
    np.savez_compressed(logdir / f"{tag}.npz", color=color, depth=depth, tcp_xyz=xyz, tcp_rpy=rpy,
                        source_wh=np.array(F.LAST_SOURCE_WH))
    return color, depth, xyz, rpy


# ---------------------------------------------------------------- 보기
def top_z(fruit: str) -> float:
    return B.FLOOR_Z + FRUITS[fruit]["height"]


# 색이 애매해도(uncertain) 1등이 목표면 후보로 둔다 (2026-11-26: 손가락 그늘 아래 포도가 색거리 12.5 로 빠짐).
# 단 1등 거리가 UNSURE_MAX_DIST 이하, 2등과의 차가 UNSURE_MIN_MARGIN 이상. 서로 헷갈리는 쌍은 차가 CONFUSABLE_MARGIN 이상.
UNSURE_MAX_DIST = 16.0
UNSURE_MIN_MARGIN = 2.0
CONFUSABLE = {("grape", "blueberry"), ("blueberry", "grape"), ("strawberry", "watermelon"), ("watermelon", "strawberry")}
CONFUSABLE_MARGIN = 5.0


def color_rank(lab, refs):
    """색(Lab) → [(종류, 거리)] 가까운 순. find_items.classify 와 같은 거리."""
    w = np.array([F.L_WEIGHT, 1.0, 1.0])
    d = {n: float(np.min(np.sqrt((((np.atleast_2d(r) - np.asarray(lab, float)) * w) ** 2).sum(1)))) for n, r in refs.items()}
    return sorted(d.items(), key=lambda kv: kv[1])


def accept_unsure(rank, fruit: str) -> bool:
    (n1, d1), (n2, d2) = rank[0], rank[1]
    if n1 != fruit or d1 > UNSURE_MAX_DIST:
        return False
    need = CONFUSABLE_MARGIN if (n1, n2) in CONFUSABLE else UNSURE_MIN_MARGIN
    return d2 - d1 >= need


def scan_find(color, depth, he: HandEye, xyz, rpy, fruit: str, refs):
    items, _ = F.detect(color, depth, he, xyz, rpy, refs)
    cam = B.CameraPose.from_handeye(he, xyz, rpy)
    found, ranks = [], []
    for it in items:
        rank = color_rank(it.lab, refs)
        ranks.append(dict(rank))
        name, status = it.fruit, it.status
        if status != "ok" and accept_unsure(rank, fruit):
            name, status = fruit, "unsure"
        h = FRUITS[fruit]["height"] if name == fruit else 25.0
        if it.hole_visible:
            uv, z = it.hole_px, B.FLOOR_Z + h
        else:
            # 구멍이 안 보이면(어두운 블루베리) 덩어리 중심을 공의 가운데 높이로 본다.
            # 2026-11-26 scan_workbox_r: 구멍 위치와 차이 0.3~3 mm (수박 6 mm). 윗면 높이로 보면 7~10 mm 어긋난다.
            uv, z = it.px, B.FLOOR_Z + h / 2
        xy = cam.point_at_z(uv[0], uv[1], z)[:2]
        found.append({"fruit": name, "status": status, "color_dist": round(rank[0][1], 1), "best": rank[0][0],
                      "second": rank[1][0], "second_dist": round(rank[1][1], 1),
                      "hole": it.hole_visible, "uv": [round(float(v), 1) for v in uv], "xy": xy.round(1).tolist()})
    # 작업박스에는 같은 재료가 하나씩만 있다. 목표가 확실(ok)하게 안 잡혔으면 덩어리와 재료를 1:1 로 짝짓고
    # (색 거리 합이 가장 작게, 헝가리안), 목표에 짝지어진 덩어리가 거리 UNSURE_MAX_DIST 안이면 목표로 본다.
    # 2026-11-29: 스타푸르트가 "키위 9.1 / 스타푸르트 9.6", 다른 사진에서 "스타푸르트 8.9 / 키위 9.7",
    # 레몬이 "레몬 8.8 / 스타푸르트 9.0" 으로 빠졌다. 진짜 키위는 따로 확실하게 잡혀 있었다.
    if found and not any(f["fruit"] == fruit and f["status"] == "ok" for f in found):
        from scipy.optimize import linear_sum_assignment
        names = sorted(refs)
        cost = np.array([[min(ranks[i].get(n, 1e3), 1e3) for n in names] for i in range(len(found))])
        rows, cols = linear_sum_assignment(np.where(cost <= UNSURE_MAX_DIST, cost, 1e3))
        for i, j in zip(rows, cols):
            f = found[i]
            if names[j] == fruit and cost[i, j] <= UNSURE_MAX_DIST and f["status"] not in ("ok", "unsure"):
                f.update(fruit=fruit, status="unsure", assigned_dist=round(float(cost[i, j]), 1),
                         why="재료는 하나씩: 덩어리-재료 1:1 짝짓기에서 목표로 배정")
    return found


def find_near(color, depth, cam: B.CameraPose, expect_xy, fruit: str, refs):
    """관찰 사진에서 예상 위치 근처의 재료 덩어리 → 구멍 시선으로 위치. find_items.detect 와 같은 높이·색 방법."""
    step = F.STEP
    n_c, d = B.floor_plane(color, depth, cam.k)
    small = cv2.resize(color, (color.shape[1] // step, color.shape[0] // step), interpolation=cv2.INTER_AREA)
    dsmall = depth[step // 2::step, step // 2::step][:small.shape[0], :small.shape[1]]
    pts = F.camera_points(dsmall, cam.k, step)
    height = np.where(np.isfinite(pts[..., 2]), pts @ n_c + d, np.nan)
    obj = ((height > F.MIN_HEIGHT_MM) & (height < F.MAX_HEIGHT_MM)).astype(np.uint8) * 255
    obj = cv2.morphologyEx(obj, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    obj = cv2.morphologyEx(obj, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
    num, labels, stats, _ = cv2.connectedComponentsWithStats(obj)
    lab_img = cv2.cvtColor(small, cv2.COLOR_BGR2LAB).astype(float)
    zt = top_z(fruit)
    best = None
    for i in range(1, num):
        if stats[i, cv2.CC_STAT_AREA] < 300:
            continue
        blob = labels == i
        top_h = float(np.nanpercentile(height[blob], 90))
        top = blob & (height > top_h * 0.6)
        ys, xs = np.nonzero(top)
        if len(xs) == 0:
            continue
        u, v = xs.mean() * step + step / 2, ys.mean() * step + step / 2
        xy = cam.point_at_z(u, v, zt)[:2]
        dist = float(np.linalg.norm(xy - expect_xy))
        if dist <= SEARCH_MM and (best is None or dist < best[0]):
            best = (dist, blob, top, (u, v), top_h)
    if best is None:
        return None
    _, blob, top, uv, top_h = best
    labs = lab_img[top]
    light = labs[:, 0]
    dark = light < np.median(light) * F.HOLE_DARK_RATIO
    color_lab = np.median(labs[~dark], axis=0) if (~dark).sum() > 20 else np.median(labs, axis=0)
    name, status, d1, second, d2 = F.classify(color_lab, refs)
    hole = F.find_hole(color, blob, color_lab)
    use = hole if hole is not None else uv
    xy = cam.point_at_z(use[0], use[1], zt)[:2]
    return {"xy": xy.round(1).tolist(), "uv": [round(float(x), 1) for x in use], "hole": hole is not None,
            "fruit": name, "status": status, "color_dist": round(d1, 1), "second": second, "second_dist": round(d2, 1),
            "height_mm": round(top_h, 1)}


def look_offset(he: HandEye, yaw: float) -> np.ndarray:
    """수직 자세 TCP (0, 0, LOOK_Z) 에서 화면 LOOK_PX 가 재료 윗면 높이에서 가리키는 곳 (TCP 기준 x, y)."""
    cam = B.CameraPose.from_handeye(he, [0.0, 0.0, LOOK_Z], [VERTICAL_RX, 0.0, yaw])
    return cam.point_at_z(LOOK_PX[0], LOOK_PX[1], B.FLOOR_Z + 30.0)[:2]


# ---------------------------------------------------------------- 전체
def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("fruit", choices=sorted(FRUITS))
    ap.add_argument("--confirm-motion", action="store_true", help="로봇을 실제로 움직인다 (없으면 계획만)")
    ap.add_argument("--look", action="store_true", help="집기 전에 관찰 자세에서 다시 찾는다 (실험)")
    ap.add_argument("--face-dir", type=float,
                    help="납작한 재료의 무늬 면이 바라보는 방향 [로봇 좌표 deg, 180° 주기]. 손가락이 이 방향으로 닫힌다. 기본 rz 그대로면 70.7. "
                         "지금은 재료를 이 방향으로 놓아 두고 알려 준다 (방향 인식은 다음 단계)")
    ap.add_argument("--no-hover-check", action="store_true", help="hover 화면 확인(위치 맞춤)을 건너뛴다")
    ap.add_argument("--hover-only", action="store_true", help="재료 위 hover 에서 멈춘다 (방향·위치를 눈으로 확인할 때)")
    ap.add_argument("--allow-flip", action="store_true",
                    help=f"{SCAN_POSE} 로 갈 때 팔 모양을 바꾸는 큰 회전(J1 약 160°, 팔이 수직으로 섬)을 허락한다")
    ap.add_argument("--walls", action="store_true",
                    help="박스 벽으로도 카메라를 고친다 (박스가 밀리면 틀린다: 2026-11-26 실측 x 12 mm 더 나빠짐. 기본은 바닥만)")
    a = ap.parse_args()
    confirm = a.confirm_motion
    flat = FRUITS[a.fruit].get("flat", False)
    if flat and a.face_dir is None:
        ap.error(f"{a.fruit} 는 납작한 재료라 --face-dir 이 필요합니다 (무늬 면이 바라보는 방향, 예: 90 = ±y).")

    runlog.set_item(a.fruit)
    settings = VisionSettings.from_env()
    refs = F.load_refs()
    box_ref = B.load_ref()
    yaw = TaughtPoses(settings.pose_file).tcp(SCAN_POSE)[1][2]
    if flat:    # 손가락 닫힘 방향을 무늬 면의 법선에 맞춘다
        yaw = (yaw + (a.face_dir - GRIP_AXIS_AT_DEFAULT) + 180.0) % 360.0 - 180.0
    logdir = F.results_dir() / time.strftime(f"pick_%Y%m%d_%H%M%S_{a.fruit}")
    logdir.mkdir(parents=True, exist_ok=True)
    log = {"fruit": a.fruit, "confirm_motion": confirm, "face_dir": a.face_dir, "grasp_z": FRUITS[a.fruit]["grasp_z"],
           "top_z": top_z(a.fruit), "steps": [], "result": "running"}

    def save_log():
        (logdir / "log.json").write_text(json.dumps(log, ensure_ascii=False, indent=1))

    try:
        # 1. scan
        print(f"[1] scan: {SCAN_POSE}")
        scan_j1 = TaughtPoses(settings.pose_file).joints(SCAN_POSE)[0]
        dj1 = abs(read_joints()[0] - scan_j1)
        if confirm:
            if dj1 > FLIP_J1_DEG:
                if not a.allow_flip:
                    raise Stop(f"{SCAN_POSE} 로 가려면 J1 이 {dj1:.0f}° 돌아 팔 모양이 바뀝니다 (팔이 수직으로 섰다가 반대로 내려옴). "
                               "주변과 케이블을 확인하고 --allow-flip 을 붙여 다시 실행하세요.", "ARM_CONFIG_FLIP_NEEDED")
                # 회전 경로는 scan_workbox(같은 TCP, 2번 모양)에서 출발할 때만 계산해 봤다: TCP 가 내내 z +325 위.
                # 박스 가까이서 바로 돌면 그리퍼가 박스를 쓸고 지나갈 수 있어 먼저 scan_workbox 로 간다.
                run_tool(["pose_tool", "goto", FLIP_FROM, "--auto-mode"], f"{FLIP_FROM} 로 이동 (회전 준비)", True, "move")
                print(f"  [주의] 팔 모양을 바꿉니다: J1 {dj1:.0f}° 회전, 중간에 팔이 수직으로 섭니다 (그리퍼 최고 약 z 1080).")
            run_tool(["pose_tool", "goto", SCAN_POSE, "--auto-mode"], f"{SCAN_POSE} 로 이동", True, "scan")
        else:
            if dj1 > 5.0:
                raise Stop(f"계획만 모드는 팔이 {SCAN_POSE} 의 팔 모양이어야 합니다 (J1 차이 {dj1:.0f}°). "
                           "닿는지 계산이 지금 관절을 기준으로 하기 때문입니다.", "PLAN_PRECONDITION")
            xyz, _ = read_tcp()
            want = TaughtPoses(settings.pose_file).tcp(SCAN_POSE)[0]
            if np.linalg.norm(np.array(xyz) - np.array(want)) > SCAN_TOL_MM:
                raise Stop(f"계획만 모드는 팔이 {SCAN_POSE} 에 있어야 합니다 (지금 {np.round(xyz, 1).tolist()}).",
                           "PLAN_PRECONDITION")
        t_scan = time.monotonic()
        color, depth, xyz, rpy = capture("scan", logdir)
        he0 = HandEye.load(settings.handeye_path, width=color.shape[1])
        corr = B.correct(color, depth, B.CameraPose.from_handeye(he0, xyz, rpy), box_ref, use_walls=a.walls)
        he = corr.cam.to_handeye(xyz, rpy)          # 이번 집기 동안 쓸 손-눈
        print(f"  카메라 보정: {corr.summary()}")
        found = scan_find(color, depth, he, xyz, rpy, a.fruit, refs)
        log["steps"].append({"step": "scan", "tcp": [xyz, rpy], "correction": corr.summary(), "items": found})
        cands = [f for f in found if f["fruit"] == a.fruit and f["status"] in ("ok", "unsure")]
        for f in found:
            print(f"  {f['fruit'] or '?':10s} {f['status']:9s} 색거리 {f['color_dist']:5.1f} (1등 {f['best']}, 2등 {f['second']} {f['second_dist']:5.1f})"
                  f"  구멍 {'위' if f['hole'] else '안 보임'}  xy {f['xy']}")
        target = (min(cands, key=lambda f: (f["status"] != "ok", not f["hole"], f["xy"][1]))   # 색 확실, 구멍 보이는 것 먼저
                  if cands else None)
        vision_cause = (None if target and target["status"] == "ok" and target["hole"]
                        else "VISION_NOT_FOUND" if target is None
                        else "VISION_LOW_CONFIDENCE" if target["status"] != "ok" else "VISION_HOLE_HIDDEN")
        runlog.vision("tray_scan", "found" if target else "not_found",
                      score=target["color_dist"] if target else None, latency_s=time.monotonic() - t_scan,
                      cause_code=vision_cause,
                      detail={"target": target, "candidates": len(cands), "items": found,
                              "correction": corr.summary(), "tcp": [xyz, rpy], "walls": a.walls,
                              "photo": str(logdir / "scan.npz")})
        if not cands:
            raise Stop(f"{a.fruit} 를 찾지 못했습니다.", "VISION_NOT_FOUND")
        if not target["hole"]:
            print("  [주의] 구멍이 안 보여 덩어리 중심(공 가운데 높이)으로 위치를 정했습니다.")
        if target["status"] == "unsure":
            print(f"  [주의] 색이 애매함: 1등 {target['best']} {target['color_dist']}, 2등 {target['second']} {target['second_dist']}")
        xy = np.array(target["xy"], float)
        xy_scan = xy.copy()
        print(f"  목표 {a.fruit}: xy {xy.round(1).tolist()} (후보 {len(cands)}개)")

        # 2. 관찰 (다가가서 다시 찾기)
        off = look_offset(he, yaw)
        hover_clear_look = LOOK_Z - B.FLOOR_Z
        for i in range(MAX_LOOKS if a.look else 0):
            look = xy - off
            print(f"[2.{i + 1}] 관찰 자세: TCP ({look[0]:.1f}, {look[1]:.1f}, z {LOOK_Z:.0f})")
            if not confirm:
                print("  (계획만: 여기서 멈춤. 관찰·집기는 --confirm-motion 으로)")
                log["steps"].append({"step": "plan", "look_tcp": look.round(1).tolist(),
                                     "grasp": [*xy.round(1).tolist(), FRUITS[a.fruit]["grasp_z"]]})
                log["result"] = "plan_only"
                return
            run_tool(["tray_pick_tool", "approach", f"--x={look[0]:.1f}", f"--y={look[1]:.1f}",
                      f"--hover-clear={hover_clear_look:.1f}"], "관찰 자세로 이동", True, "look")
            color, depth, lxyz, lrpy = capture(f"look{i + 1}", logdir)
            lc = B.correct(color, depth, B.CameraPose.from_handeye(he, lxyz, lrpy), box_ref, use_walls=False)
            seen = find_near(color, depth, lc.cam, xy, a.fruit, refs)
            step = {"step": f"look{i + 1}", "tcp": [lxyz, lrpy], "correction": lc.summary(), "seen": seen}
            log["steps"].append(step)
            runlog.vision("tray_look", "found" if seen else "not_found", score=seen["color_dist"] if seen else None,
                          cause_code=None if seen else "VISION_NOT_FOUND", attempt=i + 1,
                          detail={"seen": seen, "expect_xy": xy.round(1).tolist(),
                                  "delta_mm": round(float(np.linalg.norm(np.array(seen["xy"]) - xy)), 1) if seen else None,
                                  "correction": lc.summary(), "photo": str(logdir / f"look{i + 1}.npz")})
            if seen is None:
                raise Stop(f"관찰 사진에서 예상 위치 {SEARCH_MM:.0f} mm 안에 재료가 없습니다.", "VISION_NOT_FOUND")
            new = np.array(seen["xy"], float)
            delta = float(np.linalg.norm(new - xy))
            print(f"  보임: {seen['fruit'] or '?'} ({seen['status']}, 색거리 {seen['color_dist']}) xy {new.tolist()}  수정 {delta:.1f} mm")
            if seen["fruit"] and seen["fruit"] != a.fruit:
                print(f"  [주의] 가까이서 본 색이 {seen['fruit']} 에 더 가깝습니다. scan 판단({a.fruit})을 따릅니다.")
            if np.linalg.norm(new - xy_scan) > MAX_JUMP_MM:
                raise Stop(f"scan 위치에서 {np.linalg.norm(new - xy_scan):.0f} mm 떨어진 것을 봤습니다. 다른 재료일 수 있어 멈춥니다.",
                           "VISION_JUMP")
            xy = new
            step["delta_mm"] = round(delta, 1)
            if delta < TOL_MM:
                break
        else:
            if a.look:
                raise Stop(f"{MAX_LOOKS}번 다시 봐도 {TOL_MM} mm 안으로 수렴하지 않았습니다.", "VISION_NOT_CONVERGED")

        if not confirm:
            gy = choose_yaw(xy[0], xy[1], FRUITS[a.fruit]["grasp_z"], yaw, flat)
            print(f"  (계획만: 집기 xy ({xy[0]:.1f}, {xy[1]:.1f}), 잡는 z {FRUITS[a.fruit]['grasp_z']}, "
                  f"그리퍼 rz {'닿지 않음' if gy is None else f'{gy:.1f}'}. 실제로는 --confirm-motion)")
            log["steps"].append({"step": "plan", "grasp": [*xy.round(1).tolist(), FRUITS[a.fruit]["grasp_z"]]})
            log["result"] = "plan_only"
            return

        # 3. 집기
        off = tray_pick_offset()
        if np.any(off != 0):
            print(f"  카메라 위치 보정 {off.tolist()} mm 를 더합니다 (FR5_TRAY_PICK_OFFSET): {xy.round(1).tolist()} → {(xy + off).round(1).tolist()}")
            log["steps"].append({"step": "offset", "camera_xy": xy.round(1).tolist(), "offset": off.tolist()})
            runlog.event("approach", result="info", cause_code=None,
                         detail={"pick_offset_mm": off.tolist(), "camera_xy": xy.round(1).tolist(),
                                 "target_xy": (xy + off).round(1).tolist(), "why": "FR5_TRAY_PICK_OFFSET (손목 카메라 위치 보정)"})
            xy = xy + off
        gz = FRUITS[a.fruit]["grasp_z"]
        # 기본 rz 로 바로 간다. tray_pick_tool approach 가 hover·잡는 높이의 역운동학을 먼저 보고 닿지 않으면 움직이지 않는다.
        # 그때만 choose_yaw 로 다른 방향을 찾는다 (미리 찾으면 확인마다 FR5 접속 약 4 초).
        grip_yaw = yaw
        print(f"[3] 집기: xy ({xy[0]:.1f}, {xy[1]:.1f}), 잡는 z {gz}, 그리퍼 rz {grip_yaw:.1f}")
        try:
            run_tool(["tray_pick_tool", "approach", f"--x={xy[0]:.1f}", f"--y={xy[1]:.1f}", f"--yaw={grip_yaw:.2f}"],
                     "재료 위 hover 로 이동", True, "approach")
        except Stop as e:
            if e.code != "UNREACHABLE":
                raise
            grip_yaw = choose_yaw(xy[0], xy[1], gz, yaw, flat)
            if grip_yaw is None:
                raise Stop(f"({xy[0]:.1f}, {xy[1]:.1f}) 는 " + ("이 재료 방향으로" if flat else "그리퍼를 어느 방향으로 돌려도")
                           + " 지금 팔 모양으로 닿지 않습니다 (관절 한계).", "UNREACHABLE")
            print(f"  기본 rz {yaw:.1f} 로는 닿지 않아 rz {grip_yaw:.1f} 로 갑니다")
            run_tool(["tray_pick_tool", "approach", f"--x={xy[0]:.1f}", f"--y={xy[1]:.1f}", f"--yaw={grip_yaw:.2f}"],
                     "재료 위 hover 로 이동", True, "approach")
        if hover_check.enabled() and not a.no_hover_check:
            nx, ny = hover_check.adjust(a.fruit, float(xy[0]), float(xy[1]), grip_yaw, FRUITS[a.fruit]["height"], logdir)
            if (round(nx, 1), round(ny, 1)) != (round(float(xy[0]), 1), round(float(xy[1]), 1)):
                print(f"  hover 확인으로 위치를 ({xy[0]:.1f}, {xy[1]:.1f}) → ({nx:.1f}, {ny:.1f}) 로 맞췄습니다")
                log["steps"].append({"step": "hover_adjust", "from": xy.round(1).tolist(), "to": [round(nx, 1), round(ny, 1)]})
                xy = np.array([nx, ny])
        yaw_arg = [f"--yaw={grip_yaw:.2f}"]
        if a.hover_only:
            log["steps"].append({"step": "hover", "xy": xy.round(1).tolist(), "yaw": round(grip_yaw, 1)})
            log["result"] = "hover_only"
            runlog.event("pick", result="ok", detail={"stage": "hover", "xy": xy.round(1).tolist(),
                                                      "yaw": round(grip_yaw, 1), "grasp_z": gz, "log_dir": str(logdir)})
            print(f"hover 에서 멈춤. 이어서 잡으려면: tray_pick_tool grasp --x={xy[0]:.1f} --y={xy[1]:.1f} --grasp-z={gz} "
                  f"--yaw={grip_yaw:.2f} --confirm-motion")
            return
        out = run_tool(["tray_pick_tool", "grasp", f"--x={xy[0]:.1f}", f"--y={xy[1]:.1f}", f"--grasp-z={gz}"] + yaw_arg,
                       "집기", True, "grasp")
        log["steps"].append({"step": "grasp", "xy": xy.round(1).tolist(), "grasp_z": gz, "yaw": round(grip_yaw, 1)})
        log["result"] = "success" if "집기 성공" in out else "unknown"
        runlog.event("pick", result="ok" if log["result"] == "success" else "fail",
                     cause_code=None if log["result"] == "success" else "GRASP_UNCONFIRMED",
                     detail={"stage": "grasp", "xy": xy.round(1).tolist(), "yaw": round(grip_yaw, 1), "grasp_z": gz,
                             "log_dir": str(logdir)})
        print(f"완료: {a.fruit} 를 잡고 hover 높이에 있습니다." if log["result"] == "success" else "집기 결과를 확인하세요.")
    except Stop as e:
        log["result"] = f"stopped: {e}"
        if confirm:     # 계획만 모드는 팔을 움직이지 않으므로 실행 로그에 남기지 않는다
            runlog.event("pick", result="fail", cause_code=e.code, detail={"reason": str(e), "log_dir": str(logdir)})
        print(f"[멈춤] {e}")
        sys.exit(1)
    finally:
        save_log()
        print(f"기록: {logdir}")


if __name__ == "__main__":
    main()
