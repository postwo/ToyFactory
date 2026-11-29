"""납작한 재료: 확인 자세 사진에서 카메라 정면이 민무늬 면(plain, 잡아도 됨)인지 무늬 면(pattern, 90° 틀림)인지 판단한다.

사용자 기준 (2026-11-27): 정면 윤곽이 재료 모양(오렌지 반원, 스타푸르트 별)이면 무늬 면이 정면 → 손가락이 민무늬 면을 잡게 되어 틀림.
2026-11-29 자동 키팅에서 orient_check 의 앞 테두리 각도(+0.1°)만 보고 오렌지 무늬 면을 정면에 둔 채 내려가다 사용자가 비상정지
(앞 테두리는 방향이 맞든 90° 틀리든 손가락과 나란하다 → 각도로는 면을 가릴 수 없다). 그래서 윤곽으로 따로 판단한다.

특징 (확인 자세 사진 21장, 11-27~11-29, 사람이 눈으로 정답을 붙임. 재료당 7장뿐이라 기준이 빠듯하다):
  오렌지 (3.6 x 2.2 반원): 색 덩어리 가로/세로  무늬 정면 1.01~1.06, 민무늬 정면 0.84~0.85
                           앞 아래 테두리 길이  무늬 정면 27~32 mm, 민무늬 정면 24~25 mm  → 둘이 같은 답일 때만 판정
  스타푸르트 (별):          색 덩어리는 바닥으로 번져 못 쓴다. 앞 아래 테두리가 별 모서리로 끊겨
                           무늬 정면 = 조각 2개 또는 점 50~95, 민무늬 정면 = 조각 1개, 점 159~192
  그 밖의 납작한 재료는 아직 기준이 없다 → unknown.
자동 키팅(run_kitting)은 rz 와 rz±90 두 자세에서 이 판단을 하고, 정확히 하나만 plain 일 때만 그 방향으로 잡는다.

  python3 kitting/face_check.py results/kitting/orient_check_20261129/orange_check_115855.npz orange
"""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import cv2  # noqa: E402
import numpy as np  # noqa: E402

import flat_pose as FP  # noqa: E402
import pick_item as P  # noqa: E402

COLOR_TH = 22.0                 # two_view_collect.COLOR_TH 와 같다 (관찰 사진은 화이트밸런스가 바뀐다)
MIN_BLOB_PX = 3000
ORANGE_ASPECT_SPLIT = 0.93      # 가로/세로: 이보다 크면 무늬 면 정면
ORANGE_EDGE_SPLIT_MM = 26.0     # 앞 아래 테두리: 이보다 길면 무늬 면 정면
STAR_PLAIN_MIN_PTS = 130        # 민무늬 정면: 테두리 조각 1개 + 점 이만큼 이상
STAR_PATTERN_MAX_PTS = 110      # 무늬 정면: 조각 2개 이상이거나 점 이만큼 이하
LOOK_PX = (960.0, 780.0)
RULE_ITEMS = ("orange", "starfruit")   # 판단 기준이 있는 재료. 나머지 납작한 재료는 아직 unknown        # 확인 자세에서 재료가 오는 화면 자리 (pick_item.LOOK_PX)


def blob_aspect(color: np.ndarray, name: str) -> float | None:
    """화면 가운데(LOOK_PX) 근처 같은 색 덩어리의 가로/세로 (바운딩 박스)."""
    refs = P.F.load_refs()
    lab = cv2.cvtColor(color, cv2.COLOR_BGR2LAB).astype(float)
    w = np.array([P.F.L_WEIGHT, 1.0, 1.0])
    ref = np.atleast_2d(refs[name])
    dist = np.min(np.sqrt((((lab[..., None, :] - ref[None, None]) * w) ** 2).sum(-1)), -1)
    m = ((dist < COLOR_TH) & (P.F.cardboard_mask(color) == 0)).astype(np.uint8)
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((7, 7), np.uint8))
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))
    n, _, st, ce = cv2.connectedComponentsWithStats(m)
    big = [i for i in range(1, n) if st[i, cv2.CC_STAT_AREA] > MIN_BLOB_PX]
    if not big:
        return None
    s = st[min(big, key=lambda i: np.hypot(ce[i][0] - LOOK_PX[0], ce[i][1] - LOOK_PX[1]))]
    return float(s[cv2.CC_STAT_WIDTH]) / float(s[cv2.CC_STAT_HEIGHT])


def classify(npz: str, name: str) -> tuple[str, dict]:
    """("plain" | "pattern" | "unknown", 근거). plain = 정면이 민무늬 면 = 이 rz 로 잡아도 된다."""
    r = FP.analyze(str(npz), name) or {}
    segs = r.get("segs") or []
    seg = segs[0] if segs else {}
    feat = {"segs": len(segs), "edge_len_mm": round(seg.get("len", 0.0), 1), "edge_pts": int(seg.get("n", 0))}
    if name == "orange":
        aspect = blob_aspect(np.load(npz)["color"], name)
        feat["aspect"] = None if aspect is None else round(aspect, 2)
        if aspect is None or not segs:
            return "unknown", feat
        by_aspect = "pattern" if aspect > ORANGE_ASPECT_SPLIT else "plain"
        by_edge = "pattern" if seg["len"] > ORANGE_EDGE_SPLIT_MM else "plain"
        feat.update(by_aspect=by_aspect, by_edge=by_edge)
        return (by_aspect if by_aspect == by_edge else "unknown"), feat
    if name == "starfruit":
        if not segs:
            return "unknown", feat
        if len(segs) == 1 and seg["n"] >= STAR_PLAIN_MIN_PTS:
            return "plain", feat
        if len(segs) >= 2 or seg["n"] <= STAR_PATTERN_MAX_PTS:
            return "pattern", feat
        return "unknown", feat
    return "unknown", feat


if __name__ == "__main__":
    verdict, f = classify(sys.argv[1], sys.argv[2])
    print(verdict, f)
