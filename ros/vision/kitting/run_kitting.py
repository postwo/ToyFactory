#!/usr/bin/env python3
"""키팅 자동 실행: 작업박스의 재료를 정한 순서대로 집어 LIMO 위 키트박스 1번 칸부터 차례로 넣는다. 사람에게 묻지 않고 이어서 한다.
사람은 옆에서 비상정지 버튼을 들고 지켜본다 (2026-11-29 사용자 결정). 어느 단계든 실패하면 그 자리에서 전체를 멈춘다.

흐름 (기존 도구를 그대로 부르고, 이 파일은 순서와 멈춤 판단만 한다)
  0. 실행 로그 시작 (analysis.fr5_run start kitting)
  1. 키트박스 칸 찾기: 빈손으로 scan_kitbox_r 에서 한 번 찍어 다섯 칸 위치를 구한다 (place_item 과 같은 kitbox_slots).
     시작할 때 박스는 비어 있다고 본다 (5번 칸은 이 자세에서 그리퍼에 가려 비었는지 모르지만 위치는 박스 모델로 나온다).
     LIMO·박스는 고정되어 있지 않으므로, 재료를 하나 넣고 빈손으로 scan_kitbox_r 에 돌아올 때마다 다시 찍어 칸 위치를 새로 구한다.
     그리퍼가 꺼져 있으면(활성화 0) 여기서 빈손으로 켜고 100 % 연다.
  2. 재료마다 (n 번째 재료 → n 번 칸):
     a. scan_workbox_r 로 가서 그리퍼가 열려 있는지 확인 (열려 있지 않으면 멈춤. 작업박스 위에서는 열지 않는다)
     b. 집기
        공 모양: pick_item.py <재료> --confirm-motion (scan → 카메라 보정 → hover → 잡고 hover 높이)
        납작한 재료: pick_item.py 계획만으로 위치 → orient_check.py 로 rz 와 rz±90 두 확인 자세를 찍고
                     face_check 로 정면이 민무늬 면인지 본다. 정확히 한 쪽만 민무늬일 때 그 rz 로 잡는다 (아니면 멈춤).
                     (2026-11-29: 앞 테두리 각도만 믿고 무늬 면을 잡으러 내려가 사용자가 비상정지 → 면 판단 추가)
                     앞 테두리가 5° 넘게 비뚤면 한 번 다시 → 관찰 높이에서 바로 hover → tray_pick_tool grasp
     c. 옮기기: scan_workbox_r → scan_kitbox_r (2026-11-28 에 확인한 경로)
     d. 놓기: 칸 위 z 150 → 놓는 높이(place_item.place_z) 까지 내림 → 그리퍼 100 % 열기 → z 150 → scan_kitbox_r
  3. 실행 로그 끝 (done, 멈췄으면 fail 과 원인 코드)

실행 (ros/vision 에서, manipulator/.env 를 불러온 셸):
  source /opt/ros/humble/setup.bash && export ROS_DOMAIN_ID=87
  set -a; source ../manipulator/.env; set +a
  PYTHONNOUSERSITE=1 python3 kitting/run_kitting.py                       # 계획만: 움직이지 않는다 (팔이 scan_kitbox_r 이면 칸 찾기까지)
  PYTHONNOUSERSITE=1 python3 kitting/run_kitting.py --confirm-motion      # 실제로 한다
  --items blueberry,strawberry,orange,grape,starfruit  (기본값. n 번째 재료 → n 번 칸)
  --items orange,grape,starfruit --start-slot 3        (이어서: 1·2번이 이미 찼을 때)
기록: results/kitting/run_<시각>/ (칸 사진, log.json) + FR5 실행 로그 runs/<실행>/fr5_log/
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import cv2  # noqa: E402
import numpy as np  # noqa: E402

import face_check as FC  # noqa: E402
import kitbox_slots as K  # noqa: E402
import pick_item as P  # noqa: E402
import place_item as PL  # noqa: E402
import runlog  # noqa: E402
from handeye import HandEye  # noqa: E402
from settings import VisionSettings  # noqa: E402
from taught_poses import TaughtPoses  # noqa: E402

REPO = HERE.parents[2]
DEFAULT_ITEMS = "blueberry,strawberry,orange,grape,starfruit"
WORK_POSE = "scan_workbox_r"
KIT_POSE = "scan_kitbox_r"
START_TOL_MM = 10.0            # 시작할 때 팔이 두 scan 자세 중 하나에 이만큼 안에 있어야 한다
GRIPPER_OPEN_MIN = 90          # 집기 전에 그리퍼 위치가 이 % 이상이어야 열린 것
SLOT_HOVER_Z = 150.0           # 칸 위에서 내리기 전·올린 뒤 높이 (2026-11-28 실행과 같다)
PLACE_MIN_Z = 70.0             # 놓을 때 이 아래로는 내려가지 않는다 (재료 바닥 69 + 그리퍼)
BOX_THETA_TOL = 15.0           # 키트박스 방향이 90° 에서 이보다 벗어나면 칸 찾기가 틀린 것으로 보고 멈춘다.
                               # 사람이 LIMO·박스를 놓아 조금 돌아갈 수 있다 (11-28 91°, 11-29 99°. 사용자: 화면으로 매번 다시 찾을 것)
BOX_SCORE_MAX = 10.0           # 박스 모델 맞춤 점수 [px] (11-28 실측 5.7)
# 칸 찾기 위치에 더할 보정 (x, y) [mm]. 환경 변수 FR5_KITBOX_PLACE_OFFSET="dx,dy" 로 바꾼다.
# 2026-11-29 첫 실행: 1번 칸에서 블루베리가 초록 끝 벽에 바짝 붙어 내려가 사용자가 비상정지 → 사용자 지시 +y 1 mm.
PLACE_OFFSET_DEFAULT = "0,1"
EDGE_TOL_DEG = 5.0             # 납작한 재료: 앞 테두리와 손가락 닫힘 방향 차이 허용 (사용자 규칙 5°)
FLAT_FACE_DIR_PLAN = 70.7
ANCHOR_FILE = "kitbox_placed.json"   # results/kitting/ 아래. 실제로 넣은 칸 자리 (칸 찾기 보정의 기준)
ANCHOR_MAX_AGE_S = 3 * 3600          # 이보다 오래된 기준은 쓰지 않는다 (LIMO 가 움직였을 수 있다)
ANCHOR_SHIFT_MIN_MM = 3.0            # 새로 찾은 칸이 기준과 이보다 다르면 기준에 맞춰 옮긴다
ANCHOR_SHIFT_MAX_MM = 15.0           # 이보다 다르면 LIMO·박스가 움직인 것 → 멈춘다
CONNECT_TRIES = 6
BASE_RZ = -109.29              # scan_workbox_r 의 rz (orient_check base). 90° 돌릴 때 이쪽에 가까운 것을 먼저      # 계획만 위치를 얻을 때 넘기는 값 (위치에는 영향 없음)


class Stop(Exception):
    def __init__(self, msg: str, code: str):
        super().__init__(msg)
        self.code = code


# ---------------------------------------------------------------- 도구 호출
def stream(cmd: list[str], what: str, cwd: Path) -> tuple[int, str]:
    """하위 스크립트를 실행하며 출력을 그대로 보여 주고 모은다."""
    print(f"  $ {' '.join(Path(c).name if i == 1 else c for i, c in enumerate(cmd[1:], 1))}")
    p = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=os.environ.copy())
    lines = []
    for line in p.stdout:
        print("    " + line.rstrip())
        lines.append(line)
    return p.wait(), "".join(lines)


def tool(args: list[str], what: str, step: str, slot: int | None = None) -> str:
    """C++ 도구 실행 (pick_item.run_tool 과 같고, 칸 번호를 GLR_SLOT 으로 넘긴다). 실패하면 멈춘다."""
    cmd = [str(P.TOOLS / args[0])] + args[1:] + ["--confirm-motion"]
    print(f"  $ {args[0]} {' '.join(args[1:])}")
    env = runlog.env(step, slot=slot)
    for attempt in range(CONNECT_TRIES):    # 2026-11-29: 연결이 몇 초씩 끊겨 3번·2초로는 모자랐다 (4번 칸 그리퍼 열기)
        r = subprocess.run(cmd, capture_output=True, text=True, cwd=P.TOOLS.parent, env=env)
        out = r.stdout + r.stderr
        if r.returncode != 0 and "로봇 연결 실패" in out and "[이동]" not in out and attempt < CONNECT_TRIES - 1:
            print("    (연결 실패, 3 초 뒤 다시 시도)")
            runlog.event(step, result="retry", cause_code="CONNECT_FAIL", slot=slot,
                         detail={"cmd": args[0], "what": what, "attempt": attempt + 1})
            time.sleep(3.0)
            continue
        break
    for line in out.splitlines():
        if any(s in line for s in ("[이동]", "[오류]", "[실패]", "도착", "그리퍼 위치", "집기 성공")):
            print("    " + line)
    if r.returncode != 0:
        errors = [ln.strip() for ln in out.splitlines() if "[오류]" in ln or "[실패]" in ln][-5:]
        runlog.event(step, result="fail", cause_code="TOOL_FAILED", slot=slot,
                     detail={"cmd": " ".join(args), "what": what, "exit_code": r.returncode, "errors": errors})
        raise Stop(f"{what} 실패 (종료 코드 {r.returncode})", "TOOL_FAILED")
    return out


def goto(pose: str, step: str, slot: int | None = None) -> None:
    tool(["pose_tool", "goto", pose, "--auto-mode"], f"{pose} 로 이동", step, slot)


def move_to(x: float, y: float, z: float, rz: float, what: str, step: str, slot: int | None = None,
            min_z: float = P.B.FLOOR_Z + 2, max_travel: float = 200.0) -> None:
    """수직 그리퍼 직선 이동 (nudge_tool to). 먼저 역운동학으로 닿는지 본다."""
    if not P.reachable(x, y, z, rz):
        raise Stop(f"{what}: ({x:.1f}, {y:.1f}, z {z:.1f}) rz {rz:.1f} 에 닿지 않습니다.", "UNREACHABLE")
    tool(["nudge_tool", "to", f"--ax={x:.1f}", f"--ay={y:.1f}", f"--az={z:.1f}", f"--arx={P.VERTICAL_RX}", "--ary=0",
          f"--arz={rz:.2f}", f"--min-z={min_z:.0f}", f"--max-travel={max_travel:.0f}"], what, step, slot)


def gripper_info() -> tuple[bool, int]:
    """(활성화 여부, 위치 [%] 100 = 열림). gripper_tool info 를 읽는다 (움직이지 않음)."""
    for _ in range(CONNECT_TRIES):
        r = subprocess.run([str(P.TOOLS / "gripper_tool"), "info"], capture_output=True, text=True, cwd=P.TOOLS.parent)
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


def fr5_run(*args: str) -> None:
    subprocess.run([sys.executable, "-m", "analysis.fr5_run", *args], cwd=REPO, check=True)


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


def find_slots(logdir: Path, confirm: bool) -> list[tuple[float, float]]:
    """빈손, scan_kitbox_r 에서 찍어 다섯 칸 위치. 시작할 때 박스는 비어 있다고 본다."""
    settings = VisionSettings.from_env()
    t0 = time.monotonic()
    tag = time.strftime("kitbox_%H%M%S")
    color, depth, xyz, rpy = P.capture(tag, logdir)
    cam = P.B.CameraPose.from_handeye(HandEye.load(settings.handeye_path, width=color.shape[1]), xyz, rpy)
    fit = K.find_slots(color, cam, K.RIM_Z_DEFAULT)
    cv2.imwrite(str(logdir / f"{tag}_slots.jpg"), K.draw(color, cam, fit))
    print(f"  박스: ({fit.x:.1f}, {fit.y:.1f}) 방향 {fit.theta_deg:.1f}°, 테두리 z {fit.rim_z:.0f}, 맞춤 점수 {fit.score:.2f} px")
    for k, ((x, y), occ) in enumerate(zip(fit.slots, fit.occupied)):
        print(f"  {k + 1}번 칸: ({x:.1f}, {y:.1f})  {'모름' if occ is None else '차 있음' if occ else '비어 있음'}")
    bad = abs(fit.theta_deg - 90.0) > BOX_THETA_TOL or fit.score > BOX_SCORE_MAX
    full = [k + 1 for k, occ in enumerate(fit.occupied) if occ]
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
    return anchor_slots([(float(x), float(y)) for x, y in fit.slots], load_anchors(), confirm)


def pick_ball(item: str) -> None:
    code, out = stream([sys.executable, str(HERE / "pick_item.py"), item, "--confirm-motion"], f"{item} 집기", HERE.parent)
    if code != 0 or "완료:" not in out:
        raise Stop(f"{item} 집기 실패 (pick_item 종료 코드 {code})", "PICK_FAILED")


def wrap(a: float) -> float:
    return (a + 180.0) % 360.0 - 180.0


def orient(item: str, x: float, y: float, rz: float | None) -> tuple[float, float | None, str]:
    """orient_check 실행 → (잡을 rz, 앞 테두리 차이 deg 또는 None, 확인 사진 경로)."""
    cmd = [sys.executable, str(HERE / "orient_check.py"), item, f"{x:.1f}", f"{y:.1f}", "--confirm-motion"]
    if rz is not None:
        cmd.insert(-1, f"--rz={rz:.2f}")
    code, out = stream(cmd, f"{item} 방향 확인", HERE.parent)
    if code != 0:
        raise Stop(f"{item} 방향 확인 실패 (orient_check 종료 코드 {code})", "ORIENT_FAILED")
    rzs = re.findall(r"\[2\.\d\] 확인 자세: .* rz (-?[\d.]+)", out)
    photo = re.search(r"확인 자세에서 멈춤\. 사진: (\S+\.npz)", out)
    if not rzs or not photo:
        raise Stop(f"{item}: orient_check 결과에서 rz 나 사진을 읽지 못했습니다.", "ORIENT_FAILED")
    off = re.search(r"차이 ([+-]?[\d.]+)°", out)
    return float(rzs[-1]), (float(off.group(1)) if off else None), photo.group(1)


def face(item: str, photo: str, rz: float) -> str:
    verdict, feat = FC.classify(photo, item)
    print(f"  정면 판단 (rz {rz:.1f}): {verdict}  {feat}")
    runlog.vision("face", verdict, cause_code=None if verdict != "unknown" else "FACE_UNKNOWN",
                  detail={"grip_rz": round(rz, 2), "photo": photo, **feat})
    return verdict


def pick_flat(item: str) -> None:
    # 1) 위치: pick_item 계획만 (팔은 scan_workbox_r 에 있다. 움직이지 않음)
    code, out = stream([sys.executable, str(HERE / "pick_item.py"), item, f"--face-dir={FLAT_FACE_DIR_PLAN}"],
                       f"{item} 위치 찾기", HERE.parent)
    m = re.search(r"집기 xy \((-?[\d.]+), (-?[\d.]+)\)", out)
    if code != 0 or not m:
        raise Stop(f"{item} 를 작업박스에서 찾지 못했습니다.", "VISION_NOT_FOUND")
    cx, cy = float(m.group(1)), float(m.group(2))
    # 2) 방향: 첫 판단 rz 와 90° 돌린 rz 두 자세에서 정면을 본다. 정확히 하나만 민무늬여야 한다.
    rz_a, off_a, photo_a = orient(item, cx, cy, None)
    v_a = face(item, photo_a, rz_a)
    v_b, rz_b, off_b = None, None, None
    for cand in sorted((wrap(rz_a + 90.0), wrap(rz_a - 90.0)), key=lambda r: abs(wrap(r - BASE_RZ))):
        try:
            rz_b, off_b, photo_b = orient(item, cx, cy, cand)
        except Stop as e:
            print(f"  rz {cand:.1f} 확인 실패 ({e}) → 반대쪽 90° 로")
            continue
        v_b = face(item, photo_b, rz_b)
        break
    if v_b is None:
        raise Stop(f"{item}: 90° 돌린 확인 자세에 갈 수 없습니다.", "ORIENT_FAILED")
    if (v_a, v_b) == ("plain", "pattern"):
        rz, off = rz_a, off_a
    elif (v_a, v_b) == ("pattern", "plain"):
        rz, off = rz_b, off_b
    else:
        raise Stop(f"{item}: 두 방향의 정면 판단이 ({v_a}, {v_b}) 라 어느 쪽이 민무늬인지 정할 수 없습니다.", "FACE_UNDECIDED")
    print(f"  잡을 방향: rz {rz:.1f} (정면 민무늬)")
    if off is None:
        raise Stop(f"{item}: 앞 테두리를 못 찾아 손가락 각도를 확인할 수 없습니다.", "ORIENT_EDGE_NOT_FOUND")
    if abs(off) > EDGE_TOL_DEG:
        print(f"  앞 테두리 차이 {off:+.1f}° → rz {rz + off:.1f} 로 한 번 다시 확인")
        rz, off, photo = orient(item, cx, cy, rz + off)
        if off is None or abs(off) > EDGE_TOL_DEG:
            raise Stop(f"{item}: 다시 돌려도 앞 테두리 차이가 {off}° 입니다 (허용 {EDGE_TOL_DEG}°).", "ORIENT_EDGE_OFF")
        if face(item, photo, rz) != "plain":
            raise Stop(f"{item}: 각도를 고친 뒤 정면이 민무늬로 보이지 않습니다.", "FACE_UNDECIDED")
    # 3) hover (관찰 높이에서 바로) → 집기. 위치는 카메라 xy + 손목 카메라 보정 (pick_item 과 같다)
    dx, dy = P.tray_pick_offset()
    gx, gy, gz = cx + dx, cy + dy, P.FRUITS[item]["grasp_z"]
    print(f"  집기: 카메라 ({cx:.1f}, {cy:.1f}) + 보정 ({dx:+.0f}, {dy:+.0f}) → ({gx:.1f}, {gy:.1f}), z {gz}, rz {rz:.1f}")
    if not P.reachable(gx, gy, gz, rz):
        raise Stop(f"{item}: 잡는 자리 ({gx:.1f}, {gy:.1f}, z {gz}) rz {rz:.1f} 에 닿지 않습니다.", "UNREACHABLE")
    move_to(gx, gy, P.B.FLOOR_Z + P.HOVER_CLEAR, rz, "재료 위 hover", "approach")
    runlog.event("pick", result="ok", detail={"stage": "hover", "xy": [round(cx, 1), round(cy, 1)], "yaw": round(rz, 1),
                                              "grasp_z": gz, "target_xy": [round(gx, 1), round(gy, 1)]})
    out = tool(["tray_pick_tool", "grasp", f"--x={gx:.1f}", f"--y={gy:.1f}", f"--grasp-z={gz}", f"--yaw={rz:.2f}"],
               "집기", "grasp")
    if "집기 성공" not in out:
        runlog.event("pick", result="fail", cause_code="GRASP_UNCONFIRMED", detail={"stage": "grasp"})
        raise Stop(f"{item}: 집기 성공을 확인하지 못했습니다.", "GRASP_UNCONFIRMED")
    runlog.event("pick", result="ok", detail={"stage": "grasp", "xy": [round(gx, 1), round(gy, 1)], "yaw": round(rz, 1)})


def place_offset() -> tuple[float, float]:
    raw = os.environ.get("FR5_KITBOX_PLACE_OFFSET", PLACE_OFFSET_DEFAULT)
    try:
        dx, dy = (float(v) for v in raw.split(","))
    except ValueError:
        raise Stop(f"FR5_KITBOX_PLACE_OFFSET='{raw}' 는 'dx,dy' 형식이 아닙니다.", "CONFIG_ERROR")
    return dx, dy


def hover_z(x: float, y: float) -> float | None:
    """칸 위 기다릴 높이: SLOT_HOVER_Z(150) 가 닿으면 그것, 아니면 place_item 후보(130, 110, 100) 중 닿는 가장 높은 것."""
    return PL.reach_height(x, y, PL.PLACE_RZ)


def place(item: str, slot: int, xy: tuple[float, float]) -> None:
    dx, dy = place_offset()
    x, y = xy[0] + dx, xy[1] + dy
    if dx or dy:
        print(f"  칸 위치 보정 ({dx:+.1f}, {dy:+.1f}) mm (FR5_KITBOX_PLACE_OFFSET): ({xy[0]:.1f}, {xy[1]:.1f}) → ({x:.1f}, {y:.1f})")
        runlog.event("place", result="info", slot=slot, detail={"slot_xy": [round(xy[0], 1), round(xy[1], 1)],
                                                                "offset_mm": [dx, dy], "target_xy": [round(x, 1), round(y, 1)]})
    z = PL.place_z(item)
    hz = hover_z(x, y)
    if hz is None:
        raise Stop(f"{slot}번 칸 ({x:.1f}, {y:.1f}) 위에 닿는 높이가 없습니다 (rz {PL.PLACE_RZ}).", "UNREACHABLE")
    print(f"  {slot}번 칸 ({x:.1f}, {y:.1f}): z {hz:.0f} → z {z:.1f} 에서 놓기")
    move_to(x, y, hz, PL.PLACE_RZ, f"{slot}번 칸 위", "place", slot, min_z=PLACE_MIN_Z, max_travel=500)
    move_to(x, y, z, PL.PLACE_RZ, f"{slot}번 칸 놓는 높이", "place", slot, min_z=PLACE_MIN_Z, max_travel=100)
    tool(["gripper_tool", "move", "100", "--index", os.environ.get("FR5_GRIPPER_INDEX", "1")], "그리퍼 열기", "release", slot)
    move_to(x, y, hz, PL.PLACE_RZ, f"{slot}번 칸 위로 올리기", "release", slot, min_z=PLACE_MIN_Z, max_travel=100)
    goto(KIT_POSE, "move", slot)


# ---------------------------------------------------------------- 전체
def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--items", default=DEFAULT_ITEMS, help="쉼표로 구분한 재료 순서 (n 번째 → n 번 칸)")
    ap.add_argument("--start-slot", type=int, default=1,
                    help="첫 재료를 넣을 칸 (이어서 할 때. 예: 1·2번이 이미 찼으면 3). 앞 칸들은 차 있어도 된다")
    ap.add_argument("--confirm-motion", action="store_true", help="로봇을 실제로 움직인다 (없으면 계획만)")
    a = ap.parse_args()
    items = [s.strip() for s in a.items.split(",") if s.strip()]
    unknown = [i for i in items if i not in P.FRUITS]
    first = a.start_slot
    if unknown or not items or first < 1 or first + len(items) - 1 > 5:
        ap.error(f"재료는 {sorted(P.FRUITS)} 중에서, 칸은 1~5 안 (모르는 것: {unknown}, 시작 칸 {first}, 재료 {len(items)}개)")
    last = first + len(items) - 1
    os.environ.pop("FR5_POSE_FILE", None)   # 상대 경로면 TaughtPoses 가 깨진다 (도구는 manipulator 폴더 기준 기본값을 쓴다)
    confirm = a.confirm_motion
    logdir = P.F.results_dir() / time.strftime("run_%Y%m%d_%H%M%S")
    logdir.mkdir(parents=True, exist_ok=True)
    log = {"items": items, "confirm_motion": confirm, "steps": [], "result": "running"}
    started = False

    def step(**kw):
        log["steps"].append({"t": time.strftime("%H:%M:%S"), **kw})
        (logdir / "log.json").write_text(json.dumps(log, ensure_ascii=False, indent=1, default=float))

    try:
        at_kit, at_work = near_pose(KIT_POSE), near_pose(WORK_POSE)
        if not (at_kit or at_work):
            raise Stop(f"팔이 {KIT_POSE} 나 {WORK_POSE} 에 있어야 시작합니다 (그 밖의 자리에서는 벽 경로를 확인해야 함).",
                       "ARM_NOT_AT_START")
        print("계획:")
        for n, item in enumerate(items, first):
            kind = "납작 (orient_check 로 방향)" if P.FRUITS[item].get("flat") else "공 모양"
            print(f"  {n}. {item:10s} {kind:28s} → {n}번 칸, 놓는 TCP z {PL.place_z(item):.1f}")
        act, pos = gripper_info()
        print(f"그리퍼 지금: {'켜짐' if act else '꺼짐 (실행 시작 때 빈손으로 켬)'}, 위치 {pos} % (집기 전에 {GRIPPER_OPEN_MIN} % 이상이어야 함)")

        if not confirm:
            if at_kit:
                print(f"[칸 찾기] {KIT_POSE} 에서 찍습니다 (움직이지 않음)")
                slots = find_slots(logdir, False)
                for n, item in enumerate(items, first):
                    dx, dy = place_offset()
                    x, y = slots[n - 1][0] + dx, slots[n - 1][1] + dy
                    hz = hover_z(x, y)
                    ok_place = P.reachable(x, y, PL.place_z(item), PL.PLACE_RZ)
                    print(f"  {n}번 칸 ({x:.1f}, {y:.1f}): 기다릴 높이 {'닿지 않음' if hz is None else f'z {hz:.0f}'}, "
                          f"놓는 z {PL.place_z(item):.1f} {'닿음' if ok_place else '닿지 않음'}")
                step(stage="plan", slots=slots)
            else:
                print(f"(계획만: 팔이 {KIT_POSE} 에 있으면 칸 찾기까지 해 봅니다)")
            log["result"] = "plan_only"
            print(f"계획만 끝. 실제로 하려면 --confirm-motion. 기록: {logdir}")
            return

        fr5_run("start", "kitting", "--note", f"자동 키팅 run_kitting: {' → '.join(items)} → 키트박스 {first}~{last}번 칸")
        started = True
        if first == 1:
            save_anchor(0, (0.0, 0.0), reset=True)     # 새로 시작: 빈 박스라 기준 없음
        print(f"[1] 칸 찾기: {KIT_POSE} (빈손)")
        if not at_kit:
            goto(KIT_POSE, "move")
        gripper_ready_empty_hand()
        slots = find_slots(logdir, True)
        step(stage="slots", slots=slots)

        for n, item in enumerate(items, first):
            runlog.set_item(item)
            print(f"\n[{n + 1}] {item} → {n}번 칸")
            goto(WORK_POSE, "scan")
            pos = gripper_pos()
            if pos < GRIPPER_OPEN_MIN:
                runlog.event("gripper", result="fail", cause_code="GRIPPER_NOT_OPEN", detail={"gripper_pos": pos})
                raise Stop(f"집기 전 그리퍼가 열려 있지 않습니다 ({pos} %).", "GRIPPER_NOT_OPEN")
            print(f"  그리퍼 열림 확인: {pos} %")
            if P.FRUITS[item].get("flat"):
                pick_flat(item)
            else:
                pick_ball(item)
            step(stage="picked", item=item)
            goto(WORK_POSE, "carry")
            goto(KIT_POSE, "carry")
            place(item, n, slots[n - 1])
            save_anchor(n, slots[n - 1])
            step(stage="placed", item=item, slot=n)
            print(f"  {item} → {n}번 칸 완료")
            if n < last:            # 빈손으로 scan_kitbox_r 에 돌아왔다 → LIMO·박스가 움직였을 수 있으니 다시 찾는다
                print(f"  칸 위치 다시 찾기 ({KIT_POSE}, 빈손)")
                new = find_slots(logdir, True)
                moved = float(np.linalg.norm(np.array(new[n]) - np.array(slots[n])))
                print(f"  다음 칸({n + 1}번) 위치 변화 {moved:.1f} mm")
                slots = new
                step(stage="slots", slots=slots, next_slot_moved_mm=round(moved, 1))

        log["result"] = "done"
        runlog.set_item(None)
        fr5_run("end", "done", "--reason", f"자동 키팅 {len(items)}개 완료 (사람 개입 없음): " + ", ".join(
            f"{i}→{n}" for n, i in enumerate(items, first)))
        print(f"\n완료: {len(items)}개를 넣었습니다. 기록: {logdir}")
    except Stop as e:
        log["result"] = f"stopped: {e}"
        print(f"\n[멈춤] {e}  (원인 코드 {e.code}). 팔은 지금 자리에 있습니다.")
        if started:
            runlog.event("kitting", result="fail", cause_code=e.code, detail={"reason": str(e)})
            fr5_run("end", "fail", "--cause", e.code, "--reason", str(e))
        sys.exit(1)
    except KeyboardInterrupt:
        log["result"] = "interrupted"
        print("\n[중단] Ctrl+C. 하위 도구가 움직이던 중이면 그 동작은 끝까지 갈 수 있습니다 — 비상정지를 쓰세요.")
        if started:
            fr5_run("end", "aborted", "--reason", "사람이 Ctrl+C 로 중단")
        sys.exit(130)
    finally:
        step(stage="end", result=log["result"])


if __name__ == "__main__":
    main()
