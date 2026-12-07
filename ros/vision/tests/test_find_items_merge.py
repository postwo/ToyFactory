"""한 재료가 여러 덩어리로 잡힌 것을 합치는 규칙 (카메라·로봇 없이). 지름 34 mm, fx 1360, 카메라 거리 180 mm → 화면 지름 약 257 px."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "kitting"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import find_items as F  # noqa: E402

FX, Z = 1360.0, 180.0
REFS = {"blueberry": np.array([[88.0, 126.0, 99.0]]), "grape": np.array([[118.0, 134.0, 105.0]]),
        "lemon": np.array([[187.0, 128.0, 143.0]]), "starfruit": np.array([[165.0, 118.0, 154.0]])}


def item(px, fruit="", status="uncertain", lab=(100.0, 128.0, 128.0), area=4000, notes=None, dist=12.0, z=Z):
    return F.Item(id=0, fruit=fruit, status=status, color_dist=dist, second="", second_dist=20.0, lab=lab, px=px, area_px=area,
                  height_mm=30.0, hole_visible=True, hole_px=None, base_xyz=(0, 0, 0), cam_z_mm=z, notes=notes or [])


def test_pieces_on_the_same_item_become_one():
    big = item((700.0, 650.0), area=4300, lab=(137.0, 119.0, 105.0))
    glossy_top = item((779.0, 600.0), area=4600, lab=(125.0, 126.0, 100.0), notes=["깊이 없음"], dist=8.0)
    out = F.merge_duplicates([glossy_top, big], FX)
    assert len(out) == 1 and out[0].px == (700.0, 650.0)         # 위치는 깊이로 찾은 큰 덩어리
    assert any("합침" in n for n in out[0].notes)


def test_better_color_verdict_wins_but_the_shape_stays():
    big = item((700.0, 650.0), area=4300, status="uncertain", dist=11.4)
    top = item((779.0, 600.0), fruit="blueberry", status="ok", area=900, notes=["깊이 없음"], dist=5.0, lab=(92.0, 126.0, 100.0))
    out = F.merge_duplicates([big, top], FX)
    assert len(out) == 1 and out[0].fruit == "blueberry" and out[0].status == "ok" and out[0].area_px == 4300


def test_two_different_items_one_diameter_apart_stay_separate():
    a = item((700.0, 650.0), fruit="grape", status="ok", lab=(118.0, 134.0, 105.0))
    b = item((700.0 + 260.0, 650.0), fruit="lemon", status="ok", lab=(187.0, 128.0, 143.0))      # 지름만큼 떨어져 맞닿은 두 재료
    assert len(F.merge_duplicates([a, b], FX, refs=REFS)) == 2


def test_far_pieces_of_a_long_item_merge_when_the_best_guess_is_the_same_fruit():
    p1 = item((1343.0, 717.0), area=1500, lab=(215.0, 135.0, 146.0))          # 과노출 조각: 확정은 안 되지만 1등 추정은 레몬
    p2 = item((1385.0, 914.0), fruit="lemon", status="ok", area=500, lab=(194.0, 130.0, 143.0))
    out = F.merge_duplicates([p1, p2], FX, refs=REFS)
    assert len(out) == 1 and out[0].fruit == "lemon"


def test_far_pieces_with_different_guesses_do_not_merge():
    a = item((1343.0, 717.0), lab=(118.0, 134.0, 105.0))                      # 1등 추정 포도
    b = item((1385.0, 914.0), lab=(187.0, 128.0, 143.0))                      # 1등 추정 레몬
    assert len(F.merge_duplicates([a, b], FX, refs=REFS)) == 2


def test_distance_scales_with_camera_distance():
    near = item((700.0, 650.0), z=180.0)
    other = item((700.0 + 120.0, 650.0), z=180.0, lab=(60.0, 100.0, 100.0))   # 가까울 때 120 px 는 지름의 절반 → 한 재료
    assert len(F.merge_duplicates([near, other], FX)) == 1
    far_a, far_b = item((700.0, 650.0), z=560.0), item((820.0, 650.0), z=560.0, lab=(60.0, 100.0, 100.0))   # 멀 때(스캔 거리) 120 px 는 지름의 2배 → 별개
    assert len(F.merge_duplicates([far_a, far_b], FX)) == 2
