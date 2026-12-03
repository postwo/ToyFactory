"""hover 확인: 화면에서 대상 덩어리를 찾는 규칙과 화면 차이 → 팔 이동량 (카메라·로봇 없이)."""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "kitting"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import hover_check as HC  # noqa: E402


def img(blobs):
    """1920x1080 골판지색 바탕에 (u, 윗변 v, 폭, 높이, BGR) 사각형을 그린다."""
    im = np.full((1080, 1920, 3), (60, 110, 160), np.uint8)
    for u, top, w, h, bgr in blobs:
        im[top:min(1080, top + h), int(u - w / 2):int(u + w / 2)] = bgr
    return im


REFS = {"strawberry": np.array([[100.0, 200.0, 150.0]]), "kiwi": np.array([[150.0, 120.0, 190.0]])}


@pytest.fixture(autouse=True)
def fake_refs(monkeypatch):
    import find_items as F
    # 색 거리 대신 간단하게: 대상 색만 마스크에 남도록 BGR → Lab 가 REFS 와 가깝게 되는 색을 쓴다
    monkeypatch.setattr(F, "cardboard_mask", lambda c: np.zeros(c.shape[:2], np.uint8))


def lab_to_bgr(lab):
    import cv2
    return tuple(int(v) for v in cv2.cvtColor(np.uint8([[lab]]), cv2.COLOR_LAB2BGR)[0, 0])


def test_finds_the_target_blob_near_the_bottom_center():
    c = lab_to_bgr([100, 200, 150])
    seen = HC.find_target(img([(835, 960, 250, 120, c)]), "strawberry", REFS, 32.0)
    assert seen is not None and abs(seen["u"] - 835) < 5 and abs(seen["v_top"] - 960) < 5


def test_ignores_huge_blobs_like_walls_and_returns_none_when_target_is_absent():
    c = lab_to_bgr([100, 200, 150])
    assert HC.find_target(img([(960, 700, 1900, 300, c)]), "strawberry", REFS, 32.0) is None   # 벽처럼 폭이 큼
    assert HC.find_target(img([]), "strawberry", REFS, 32.0) is None                           # 아무것도 없음


def test_ignores_blobs_above_the_bottom_area():
    c = lab_to_bgr([100, 200, 150])
    assert HC.find_target(img([(835, 640, 250, 100, c)]), "strawberry", REFS, 32.0) is None   # 그리퍼 쪽 위


def test_target_top_is_lower_for_taller_items():
    assert HC.target_px(30.0)[1] == pytest.approx(993.0) and HC.target_px(22.0)[1] == pytest.approx(965.0)


def test_screen_difference_becomes_the_move_measured_today():
    """2026-12-01 오렌지: hover (578.4, 158.9) 에서 화면 (782, 951) → 손으로 맞춘 이동 (-4.9, -2.9). 모델은 0.5 mm 안에서 맞았다."""
    from handeye import HandEye
    from settings import VisionSettings
    he = HandEye.load(VisionSettings.from_env().handeye_path, width=1920)
    mv = HC.needed_move(he, [578.4, 158.9, 18.0], [-179.9, 0.0, -137.2], (782, 951), 22.0)
    assert mv == pytest.approx([-4.9, -2.9], abs=1.0)
    kiwi = HC.needed_move(he, [625.6, -16.7, 18.0], [-179.9, 0.0, 172.9], (830, 993), 30.0)   # 잘 잡은 키위 hover
    assert np.linalg.norm(kiwi) < 1.0


def test_ignores_a_matching_blob_far_from_where_the_target_should_be():
    """12-03 포도: 별과일 옆 덩어리(u 1580)를 포도로 잡아 93 mm 어긋났다며 멈췄다. 먼 덩어리는 대상이 아니다."""
    c = lab_to_bgr([100, 200, 150])
    assert HC.find_target(img([(1580, 951, 200, 120, c)]), "strawberry", REFS, 32.0) is None
    seen = HC.find_target(img([(1580, 951, 200, 120, c), (800, 930, 250, 120, c)]), "strawberry", REFS, 32.0)
    assert seen is not None and abs(seen["u"] - 800) < 5


def test_grape_hue_rule_keeps_grape_and_drops_blueberry_and_cardboard():
    """포도(색상 ~112, 채도 ~85)만 남기고 블루베리(색상 ~102, 채도 ~190)·골판지는 뺀다 (12-02·12-03 hover 사진에서 잰 값)."""
    import cv2

    def hsv_bgr(h, s, v):
        return tuple(int(x) for x in cv2.cvtColor(np.uint8([[[h, s, v]]]), cv2.COLOR_HSV2BGR)[0, 0])

    grape, blueberry = hsv_bgr(112, 85, 165), hsv_bgr(102, 190, 160)
    seen = HC.find_target(img([(700, 960, 250, 120, blueberry), (900, 940, 250, 120, grape)]), "grape", {"grape": np.zeros((1, 3))},
                          32.0, "grape")
    assert seen is not None and abs(seen["u"] - 900) < 5
    assert HC.find_target(img([(832, 940, 250, 120, blueberry)]), "grape", {"grape": np.zeros((1, 3))}, 32.0, "grape") is None


def test_search_uses_at_most_three_nearby_views():
    assert len(HC.SEARCH_STEPS) == 3 and all(np.hypot(f, r) <= HC.MAX_MOVE_MM for f, r in HC.SEARCH_STEPS)


def test_wrong_blob_first_then_found_nearby_moves_instead_of_stopping(monkeypatch, tmp_path):
    """처음 hover 사진에 먼 덩어리만 있으면 멈추지 않고 근처로 옮겨 다시 찍고, 거기서 찾으면 맞춘다."""
    import find_items as F
    import pick_item as P
    c = lab_to_bgr([100, 200, 150])
    far = img([(1580, 951, 200, 120, c)])
    tu, tv = HC.target_px(32.0, "strawberry")
    near = img([(tu, int(tv), 250, 120, c)])
    shots = iter([far, near])
    moves = []
    monkeypatch.setattr(F, "load_refs", lambda: REFS)
    monkeypatch.setattr(P, "capture", lambda *a, **k: (next(shots), None, [600.0, 0.0, 18.0], [-179.9, 0.0, -109.3]))
    monkeypatch.setattr(P, "run_tool", lambda args, *a, **k: moves.append(args))
    x, y = HC.adjust("strawberry", 600.0, 0.0, -109.3, 32.0, tmp_path)
    assert len(moves) == 1   # 근처 찾기로 한 번만 옮기고, 거기서 바로 맞음
    assert np.hypot(x - 600.0, y) == pytest.approx(np.hypot(*HC.SEARCH_STEPS[0]), abs=0.2)
