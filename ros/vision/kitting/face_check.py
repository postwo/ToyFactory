"""납작한 재료: 확인 자세 사진에서 카메라 정면이 민무늬 면(plain, 잡아도 됨)인지 무늬 면(pattern, 90° 틀림)인지 판단한다.

사용자 기준 (2026-11-27): 정면 윤곽이 재료 모양(오렌지 반원, 스타푸르트 별)이면 무늬 면이 정면 → 손가락이 민무늬 면을 잡게 되어 틀림.
2026-11-29 자동 키팅에서 orient_check 의 앞 테두리 각도(+0.1°)만 보고 오렌지 무늬 면을 정면에 둔 채 내려가다 사용자가 비상정지
(앞 테두리는 방향이 맞든 90° 틀리든 손가락과 나란하다 → 각도로는 면을 가릴 수 없다). 그래서 윤곽으로 따로 판단한다.

특징 (확인 자세 사진 21장, 11-27~11-29, 사람이 눈으로 정답을 붙임. 재료당 7장뿐이라 기준이 빠듯하다):
  오렌지 (3.6 x 2.2 반원): 색 덩어리 가로/세로  무늬 정면 1.01~1.06, 민무늬 정면 0.84~0.85
                           앞 아래 테두리 길이  무늬 정면 27~32 mm, 민무늬 정면 24~25 mm  → 둘이 같은 답일 때만 판정
  스타푸르트 (별):          색 덩어리는 바닥으로 번져 못 쓴다. 앞 아래 테두리가 별 모서리로 끊겨
                           무늬 정면 = 조각 2개 또는 점 50~95, 민무늬 정면 = 조각 1개, 점 159~192
  키위 (삼각 지붕):         색 덩어리 가로/세로  무늬 정면 0.90, 0.90 (삼각 옆면), 민무늬 정면 0.82, 0.83 (직사각 면)
                           앞 아래 테두리 길이  무늬 정면 31~33 mm, 민무늬 정면 25 mm  → 오렌지처럼 둘이 같은 답일 때만 판정
                           (2026-12-01: 라벨 사진 2장 + 사용자가 눈으로 확인한 오늘 2장, 총 4장뿐이라 기준이 빠듯하다)
  파인애플 (납작한 집):     색 덩어리 가로/세로  무늬 정면 0.92~0.99, 민무늬 정면 0.71~0.78  (8장 모두 깔끔하게 갈림)
                           앞 아래 테두리     무늬 정면 = 조각 2개 이상 또는 길이 31~33 mm, 민무늬 정면 = 조각 1개 + 23~27 mm
                           (한 장이 조각 2개로 갈라져 길이만 보면 민무늬로 오판 → 조각 수를 먼저 본다)
                           (2026-12-01: 라벨 사진 7장 + 오늘 사용자 확인 1장. 라벨 5장은 사람이 아니라 사진판독 라벨)
  용과 (납작한 박스):       색 덩어리 가로/세로  무늬 정면 0.83~0.84, 민무늬 정면 0.72~0.73
                           앞 아래 테두리 길이  무늬 정면 27.7~28.1 mm, 민무늬 정면 23.7~25.1 mm  → 둘이 같은 답일 때만 판정
  레몬 (납작한 통):         가로/세로는 겹친다 (민무늬 0.64~0.92, 무늬 0.82~0.96) → 쓰지 않는다
                           조각 개수도 못 쓴다 (2026-12-01 사용자가 첫 자세가 맞다고 한 사진이 조각 2개로 나와 오판했다)
                           앞 아래 테두리 첫 조각의 점 개수: 민무늬 정면 121~166, 무늬 정면 69~106 → 110 이하 무늬, 121 이상 민무늬, 사이는 unknown
  용과·레몬 (2026-12-01): 사용자가 사진 번호로 정면을 직접 확인한 라벨. 용과 6장(민무늬 4·무늬 2), 레몬 7장(민무늬 4·무늬 3) + 12-01 11시 사진 2장.
                           대각선으로 찍힌 사진(레몬 3·6·11)은 조각이 2개로 나와 무늬로 판정되고 → 두 방향 모두
                           plain 이 아니면 자동 키팅이 FACE_UNDECIDED 로 멈춘다 (틀리게 잡는 쪽이 아니라 멈추는 쪽).
  가로/세로가 ASPECT_SANE_MAX 보다 크면 (손가락·옆 재료와 덩어리가 합쳐진 사진) 판정하지 않는다 → unknown.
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
KIWI_ASPECT_SPLIT = 0.86        # 가로/세로: 이보다 크면 무늬 면 정면 (무늬 0.90, 민무늬 0.82~0.83)
KIWI_EDGE_SPLIT_MM = 28.0       # 앞 아래 테두리: 이보다 길면 무늬 면 정면 (무늬 31~33, 민무늬 25)
PINEAPPLE_ASPECT_SPLIT = 0.85   # 가로/세로: 이보다 크면 무늬 면 정면 (무늬 0.92~0.99, 민무늬 0.71~0.78)
PINEAPPLE_EDGE_SPLIT_MM = 29.0  # 조각 1개일 때 앞 아래 테두리: 이보다 길면 무늬 면 정면 (무늬 31~33, 민무늬 23~27)
DRAGON_ASPECT_SPLIT = 0.78      # 가로/세로: 이보다 크면 무늬 면 정면 (무늬 0.83~0.84, 민무늬 0.72~0.73)
DRAGON_EDGE_SPLIT_MM = 26.5     # 앞 아래 테두리: 이보다 길면 무늬 면 정면 (무늬 27.7~28.1, 민무늬 23.7~25.1)
LEMON_PLAIN_MIN_PTS = 121       # 레몬: 앞 아래 테두리 첫 조각의 점이 이만큼 이상이면 민무늬 정면 (민무늬 121~166)
LEMON_PATTERN_MAX_PTS = 110     # 이만큼 이하이면 무늬 정면 (무늬 69~106). 사이는 unknown
ASPECT_SANE_MAX = 1.3           # 이보다 크면 덩어리가 합쳐진 사진 (용과 1.78, 레몬 2.26~2.96)
STAR_PLAIN_MIN_PTS = 130        # 민무늬 정면: 테두리 조각 1개 + 점 이만큼 이상
STAR_PATTERN_MAX_PTS = 110      # 무늬 정면: 조각 2개 이상이거나 점 이만큼 이하
LOOK_PX = (960.0, 780.0)        # 확인 자세에서 재료가 오는 화면 자리 (pick_item.LOOK_PX)
ASPECT_EDGE_RULES = {"orange": (ORANGE_ASPECT_SPLIT, ORANGE_EDGE_SPLIT_MM), "kiwi": (KIWI_ASPECT_SPLIT, KIWI_EDGE_SPLIT_MM),
                      "pineapple": (PINEAPPLE_ASPECT_SPLIT, PINEAPPLE_EDGE_SPLIT_MM),
                      "dragonfruit": (DRAGON_ASPECT_SPLIT, DRAGON_EDGE_SPLIT_MM)}
RULE_ITEMS = ("orange", "starfruit", "kiwi", "pineapple", "dragonfruit", "lemon")   # 판단 기준이 있는 재료. 나머지 납작한 재료는 아직 unknown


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


STAR_CORNER_DEG = 15.0          # 스타푸르트 앞 테두리의 둘째 조각이 첫 조각과 이만큼 이상 꺾이면 별 모서리 = 확실히 무늬 면 정면


def star_corner(npz: str) -> bool:
    """스타푸르트 사진에서 앞 테두리가 별 모서리처럼 꺾였는가 (확실한 무늬 면).
    2026-12-03 저장 사진 22장: 무늬 면은 둘째 조각이 20~89° 꺾인 경우가 10장, 민무늬 면은 꺾인 조각이 한 번도 없었다.
    민무늬 면도 둘째 조각이 평행하게(0.2°) 잡히면 무늬로 판단되어(12-03 12:37 대시보드 실행) 두 방향 모두 pattern 으로 멈췄다."""
    r = FP.analyze(str(npz), "starfruit") or {}
    segs = r.get("segs") or []
    if len(segs) < 2:
        return False
    a0 = segs[0]["ang"]
    return any(abs((s["ang"] - a0 + 90.0) % 180.0 - 90.0) >= STAR_CORNER_DEG for s in segs[1:])


STAR_EXTENT_MARGIN_MM = 1.0    # 두 방향 비교: 폭 차이가 이만큼 이상이고
STAR_ASPECT_MARGIN = 0.02      # 가로/세로 차이가 이만큼 이상, 둘이 같은 쪽을 가리킬 때만 쓴다


def _star_shape(npz: str):
    """(폭 mm, 가로/세로). 못 재면 None."""
    r = FP.analyze(str(npz), "starfruit") or {}
    if r.get("extent") is None:
        return None
    a = blob_aspect(np.load(str(npz))["color"], "starfruit")
    return None if a is None else (float(r["extent"]), float(a))


STAR_PICK_MARGIN_PTS = 10      # 두 방향 비교: 앞 테두리 첫 조각 점이 이만큼 이상 많은 쪽이 민무늬


def star_pick_plain(npz_a: str, npz_b: str) -> int | None:
    """스타푸르트 두 방향(90° 차이) 사진 중 정면이 민무늬인 쪽 (0 = a, 1 = b). 정하지 못하면 None.
    한쪽만 별 모서리가 보이면 다른 쪽. 아니면 앞 테두리 첫 조각의 점 수를 비교한다:
    2026-11-27~12-03 짝 사진 9쌍 모두 민무늬 쪽이 더 많았다 (차이 11~87). 12-03 대시보드 실행에서는 민무늬 쪽 점이
    107~125 로 한쪽 기준(130 이상)에 못 미쳐, 무늬 쪽(94~96)과 함께 pattern/unknown 으로 멈췄다."""
    # 1) 폭(extent, mm)과 가로/세로(aspect)가 둘 다 같은 쪽이 작으면 그쪽이 민무늬. 짝 사진 11쌍 모두 무늬 쪽이 둘 다 컸다
    #    (폭 무늬 23.6~32.4 / 민무늬 21.8~24.0, 같은 쌍 안에서 차이 1.6 이상; 가로/세로 차이 0.04 이상).
    #    12-03 13:40 민무늬 쪽 앞 테두리가 9° 틀어져 꺾여 잡혀, 별 모서리 기준으로는 두 쪽 다 무늬로 보였다.
    fa, fb = _star_shape(npz_a), _star_shape(npz_b)
    if fa and fb:
        de, dr = fa[0] - fb[0], fa[1] - fb[1]
        if abs(de) >= STAR_EXTENT_MARGIN_MM and abs(dr) >= STAR_ASPECT_MARGIN and (de > 0) == (dr > 0):
            return 1 if de > 0 else 0
    ca, cb = star_corner(npz_a), star_corner(npz_b)
    if ca != cb:
        return 1 if ca else 0
    if ca and cb:
        return None

    def pts(p):
        segs = (FP.analyze(str(p), "starfruit") or {}).get("segs") or []
        return int(segs[0]["n"]) if segs else 0
    na, nb = pts(npz_a), pts(npz_b)
    if abs(na - nb) < STAR_PICK_MARGIN_PTS:
        return None
    return 0 if na > nb else 1


def classify(npz: str, name: str) -> tuple[str, dict]:
    """("plain" | "pattern" | "unknown", 근거). plain = 정면이 민무늬 면 = 이 rz 로 잡아도 된다."""
    r = FP.analyze(str(npz), name) or {}
    segs = r.get("segs") or []
    seg = segs[0] if segs else {}
    feat = {"segs": len(segs), "edge_len_mm": round(seg.get("len", 0.0), 1), "edge_pts": int(seg.get("n", 0))}
    if name in ASPECT_EDGE_RULES:
        aspect_split, edge_split = ASPECT_EDGE_RULES[name]
        aspect = blob_aspect(np.load(npz)["color"], name)
        feat["aspect"] = None if aspect is None else round(aspect, 2)
        if aspect is None or aspect > ASPECT_SANE_MAX:
            return "unknown", feat
        by_aspect = "pattern" if aspect > aspect_split else "plain"
        if not segs:
            # 2026-12-04: 파인애플 rz -65.0 사진에서 앞 테두리를 못 찾아(조각 0개) 가로/세로 판단도 남기지 않았다 →
            # 다른 쪽(rz -155.0, 가로/세로 무늬)과 비교하는 run_kitting._aspect_pick 을 못 써서 FACE_UNDECIDED 로 멈췄다.
            # 한 장만으로는 여전히 unknown 이고, 가로/세로 판단만 근거로 남긴다 (두 사진이 반대일 때만 run_kitting 이 따른다).
            feat["by_aspect"] = by_aspect
            return "unknown", feat
        by_edge = "pattern" if (seg["len"] > edge_split or (name == "pineapple" and len(segs) >= 2)) else "plain"
        feat.update(by_aspect=by_aspect, by_edge=by_edge)
        return (by_aspect if by_aspect == by_edge else "unknown"), feat
    if name == "lemon":
        if not segs:
            return "unknown", feat
        if seg["n"] >= LEMON_PLAIN_MIN_PTS:
            return "plain", feat
        if seg["n"] <= LEMON_PATTERN_MAX_PTS:
            return "pattern", feat
        return "unknown", feat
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
