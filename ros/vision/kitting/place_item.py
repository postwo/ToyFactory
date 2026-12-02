#!/usr/bin/env python3
"""키팅 놓기 단계: 키트박스 사진에서 칸을 찾고, 재료를 넣을 첫 빈 칸을 고른다. (지금은 칸 찾기까지만. 팔은 움직이지 않는다)

키트박스는 LIMO 위에서 위치가 조금씩 달라지므로 고정 자세를 쓰지 않고, 빈손으로 scan_kitbox_r 에서 찍은 사진으로 매번 찾는다
(2026-11-28 사용자와 정한 방식). 방법은 kitbox_slots.py 맨 위 설명을 본다.

흐름
  1. 사진: 팔이 scan_kitbox_r 에 있어야 한다 (빈손. 재료를 들면 화면 위쪽 가운데가 가려진다). --photo 로 저장된 사진도 된다.
  2. 칸 찾기: 박스 모델을 사진 경계선에 맞춰 다섯 칸의 중심 (x, y) 과 빈 칸을 구한다.
  3. 고르기: 초록 끝(1번)부터 첫 빈 칸. 모르는 칸(가려짐)을 만나면 건너뛰지 않고 멈춘다.
  4. 닿는지 계산 (--check-reach): 칸 중심 위로 수직 그리퍼가 닿는 가장 높은 z 를 찾는다 (움직이지 않음).
  놓는 높이는 place_z(재료): 블루베리 z 82.0, 그 밖의 재료는 2 mm 더 높은 z 84.0.

실행 (ros/vision, manipulator/.env 를 불러오고 ROS_DOMAIN_ID=87, PYTHONNOUSERSITE=1, FR5_POSE_FILE 빼고):
  python3 kitting/place_item.py                       # 지금 카메라로 찍어서 찾는다 (팔이 scan_kitbox_r 에 있어야 함)
  python3 kitting/place_item.py --check-reach         # + 고른 칸 위로 닿는 높이 계산
  python3 kitting/place_item.py --photo results/kitting/kitbox_20261127/scan_kitbox_r_after5_210306.npz
기록: results/kitting/place_<시각>/ (scan.npz, slots.jpg, log.json). FR5 실행 로그가 켜져 있으면 vision.jsonl 에 kind kitbox 로 남긴다.

정확도 (2026-11-28, 테두리 높이 80 고정, 사진 7장): 빈 칸 판단과 고른 칸은 7장 모두 맞음.
  위치는 실제로 넣은 자리와 하루 안에서 일정하게 어긋난다: 11-28 은 (x −5~−6.5, y −5) mm (1·2번 칸),
  11-27 은 y +4~5 mm. 칸 34 mm 에 재료 약 33 mm 라 아직 그대로 넣기에는 크다 → 칸 위 hover 에서 사람이 확인한다.
"""
import argparse
import json
import sys
import time
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
VISION = HERE.parent
sys.path.insert(0, str(VISION))
sys.path.insert(0, str(HERE))

import box_correct as B  # noqa: E402
import find_items as F  # noqa: E402
import kitbox_slots as K  # noqa: E402
import pick_item as P  # noqa: E402
import runlog  # noqa: E402
from handeye import HandEye  # noqa: E402
from settings import VisionSettings  # noqa: E402
from taught_poses import TaughtPoses  # noqa: E402

SCAN_POSE = "scan_kitbox_r"
SCAN_TOL_MM = 5.0
ITEM_BOTTOM_Z = 69.0            # 놓을 때 재료 바닥이 오는 높이 (11-27 사용자 규칙. 11-28 에 다시 정함)
TRAY_FLOOR_Z = -72.0            # 작업박스 바닥 (box_ref.json). 잡는 z 와의 차 = 그리퍼 끝에서 재료 바닥까지


# 키트박스 칸에 놓는 TCP z. 블루베리 z 82.0, 다른 재료는 그보다 2 mm 높은 z 84.0.
# 이 값으로 12-01 자동 실행과 12-02 카드 한 사이클(두 꼬치 10개)을 적재했고 칸에 모두 들어갔다.
# (이전 규칙: 재료 바닥 69 + 잡는 z − 작업박스 바닥 = 80~83. 11-28 에 모든 재료를 z 80.5 로 내렸더니
#  긴 딸기가 칸 바닥을 눌러 고장 5/1 이 난 적이 있다. 82/84 로 정한 날짜와 근거는 기록이 없다.)
BLUEBERRY_PLACE_Z = 82.0
OTHER_EXTRA_MM = 2.0


def place_z(fruit: str) -> float:
    """놓는 TCP z: 블루베리 BLUEBERRY_PLACE_Z, 그 밖의 재료는 OTHER_EXTRA_MM 더 높게."""
    return BLUEBERRY_PLACE_Z + (0.0 if fruit == "blueberry" else OTHER_EXTRA_MM)


PLACE_Z = BLUEBERRY_PLACE_Z + OTHER_EXTRA_MM   # 재료를 모를 때 쓰는 값 (닿는지 계산용). 실제로 놓을 때는 place_z(재료)
HOVER_Z_CANDIDATES = (150.0, 130.0, 110.0, 100.0)   # 칸 위에서 기다릴 높이 후보 (높은 것부터)
PLACE_RZ = -178.7               # 11-27 에 칸에 넣을 때 쓴 그리퍼 rz (손가락이 박스 긴 벽 방향으로 닫힘)


def reach_height(x: float, y: float, rz: float):
    """칸 중심 위로 수직 그리퍼가 닿는 가장 높은 z (후보 중). 놓는 높이도 닿아야 한다. 없으면 None."""
    if not P.reachable(x, y, PLACE_Z, rz):
        return None
    for z in HOVER_Z_CANDIDATES:
        if P.reachable(x, y, z, rz):
            return z
    return None


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--photo", type=Path, help="저장된 사진(npz: color, depth, tcp_xyz, tcp_rpy)으로 찾는다")
    ap.add_argument("--rim-z", type=float, default=K.RIM_Z_DEFAULT, help="키트박스 테두리 높이 [mm]")
    ap.add_argument("--check-reach", action="store_true", help="고른 칸 위로 닿는 높이를 계산한다 (움직이지 않음)")
    a = ap.parse_args()

    settings = VisionSettings.from_env()
    logdir = F.results_dir() / time.strftime("place_%Y%m%d_%H%M%S")
    logdir.mkdir(parents=True, exist_ok=True)

    if a.photo:
        d = np.load(a.photo)
        color = d["color"]
        if "tcp_xyz" in d:
            xyz, rpy = d["tcp_xyz"].tolist(), d["tcp_rpy"].tolist()
        else:   # 자세가 없는 사진은 scan_kitbox_r 에서 찍은 것으로 본다
            xyz, rpy = TaughtPoses(settings.pose_file).tcp(SCAN_POSE)
        source = str(a.photo)
    else:
        xyz, rpy = P.read_tcp()
        want = TaughtPoses(settings.pose_file).tcp(SCAN_POSE)[0]
        if np.linalg.norm(np.array(xyz) - np.array(want)) > SCAN_TOL_MM:
            sys.exit(f"팔이 {SCAN_POSE} 에 있어야 합니다 (지금 {np.round(xyz, 1).tolist()}). 빈손으로 그 자세에서 찍습니다.")
        color, depth, xyz, rpy = P.capture("scan", logdir)
        source = str(logdir / "scan.npz")

    t0 = time.monotonic()
    cam = B.CameraPose.from_handeye(HandEye.load(settings.handeye_path, width=color.shape[1]), xyz, rpy)
    fit = K.find_slots(color, cam, a.rim_z)
    latency = time.monotonic() - t0
    target = fit.first_empty()
    cv2.imwrite(str(logdir / "slots.jpg"), K.draw(color, cam, fit))

    print(f"박스: 초록 끝 안쪽 가운데 ({fit.x:.1f}, {fit.y:.1f}), 방향 {fit.theta_deg:.1f}°, 테두리 z {fit.rim_z:.0f}, "
          f"맞춤 점수 {fit.score:.2f} px (작을수록 좋음)")
    for k, ((x, y), occ, st) in enumerate(zip(fit.slots, fit.occupied, fit.slot_stats)):
        state = "모름" if occ is None else "차 있음" if occ else "비어 있음"
        print(f"  {k + 1}번 칸: ({x:.1f}, {y:.1f})  {state}  {st}")
    log = {"source": source, "tcp": [xyz, rpy], "fit": fit.summary(), "slot_stats": fit.slot_stats,
           "place_z": PLACE_Z, "target_slot": target}

    if target is None:
        why = "모르는 칸이 있어 멈춤" if None in fit.occupied else "빈 칸 없음"
        print(f"[멈춤] 넣을 칸을 정하지 못했습니다: {why}")
    else:
        tx, ty = fit.slots[target - 1]
        print(f"넣을 칸: {target}번 ({tx:.1f}, {ty:.1f}), 놓는 높이 TCP z {PLACE_Z}")
        if a.check_reach:
            hz = reach_height(tx, ty, PLACE_RZ)
            log["hover_z"] = hz
            print(f"  수직 그리퍼(rz {PLACE_RZ}) 칸 위 기다릴 높이: "
                  + ("닿지 않음 (놓는 높이 또는 모든 후보)" if hz is None else f"z {hz:.0f}"))

    # 저장된 사진(--photo)은 지금 실행과 상관없으니 실행 로그에 남기지 않는다
    # (2026-11-28: 시험으로 돌린 사진 결과가 그날 실행 로그의 kitbox 기록 32건에 섞였다).
    if not a.photo:
        runlog.vision("kitbox", "found" if target else "no_target", score=round(fit.score, 2), latency_s=latency,
                      cause_code=None if target else ("KITBOX_SLOT_UNKNOWN" if None in fit.occupied else "KITBOX_FULL"),
                      slot=target, detail={**fit.summary(), "slot_stats": fit.slot_stats, "photo": source})
    (logdir / "log.json").write_text(json.dumps(log, ensure_ascii=False, indent=1, default=float))
    print(f"기록: {logdir}")


if __name__ == "__main__":
    main()
