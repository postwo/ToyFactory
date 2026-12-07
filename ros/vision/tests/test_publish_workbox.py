"""작업박스 재료 위치 JSON (Unity 로 가는 /perception/workbox_items) 시험. 카메라·ROS 없이."""
import json
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "kitting"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import box_correct as B  # noqa: E402
import find_items as F  # noqa: E402
import pick_item as P  # noqa: E402
from publish_workbox import apply_offset, item_entries, workbox_json  # noqa: E402

K = {"fx": 600.0, "fy": 600.0, "cx": 960.0, "cy": 540.0}
# 바로 아래를 보는 카메라: 주점 픽셀의 시선이 (600, 0) 에 닿는다 (높이와 상관없이)
CAM = B.CameraPose(R=np.diag([1.0, -1.0, -1.0]), p=np.array([600.0, 0.0, 325.0]), k=K)
REFS = {"grape": [(100.0, 120.0, 105.0)], "blueberry": [(104.0, 120.0, 107.0)], "lemon": [(190.0, 120.0, 190.0)]}


def item(i, fruit="lemon", status="ok", hole=True, lab=(190.0, 120.0, 190.0), px=(960.0, 540.0)):
    return F.Item(id=i, fruit=fruit, status=status, color_dist=3.0, second="grape", second_dist=12.0, lab=lab, px=px,
                  area_px=2500, height_mm=24.0, hole_visible=hole, hole_px=px if hole else None,
                  base_xyz=(0.0, 0.0, 0.0))


def test_offset_follows_2026_11_30_fit():
    x, y = apply_offset(557.3, 0.8)                 # 포도: 맞춘 값 (+3, -4) 에 가까운 x, y 는 상수 +2
    assert x == pytest.approx(557.3 + 2.6, abs=0.1) and y == pytest.approx(0.8 + 2.0 + 0.0, abs=0.05)
    x2, _ = apply_offset(703.9, 119.5)              # 블루베리: 맞춘 x 보정 -1 에 가까움 (잔차 1.2 mm 안)
    assert x2 - 703.9 == pytest.approx(-1.0, abs=1.3)


def test_position_is_corrected_and_scan_value_kept():
    e = item_entries([item(0)], CAM, REFS)[0]
    assert (e["x_scan"], e["y_scan"]) == (600.0, 0.0)
    assert e["x"] == pytest.approx(600.0 + 19.37 - 0.0301 * 600.0, abs=0.1) and e["y"] == pytest.approx(2.0, abs=0.1)
    assert e["z"] == pytest.approx(B.FLOOR_Z + P.FRUITS["lemon"]["height"], abs=0.1)     # 윗면 = 바닥 + 규격표 높이
    assert e["fruit"] == "lemon" and e["status"] == "ok" and e["hole_visible"] is True


def test_hole_hidden_uses_center_at_half_height_and_still_publishes():
    e = item_entries([item(0, fruit="blueberry", hole=False)], CAM, REFS)[0]
    assert e["hole_visible"] is False and e["z"] == pytest.approx(B.FLOOR_Z + P.FRUITS["blueberry"]["height"], abs=0.1)


def test_uncertain_item_named_when_first_choice_is_clear():
    e = item_entries([item(0, fruit="", status="uncertain", lab=(190.0, 121.0, 190.0))], CAM, REFS)[0]
    assert e["fruit"] == "lemon" and e["status"] == "unsure"


def test_uncertain_item_stays_unknown_when_far_from_every_color():
    e = item_entries([item(0, fruit="", status="uncertain", lab=(20.0, 200.0, 20.0))], CAM, REFS)[0]
    assert e["fruit"] == "" and e["status"] == "uncertain" and e["height_mm"] == 25.0


def test_json_has_frame_correction_and_sorted_ids():
    entries = item_entries([item(1), item(0, "grape", lab=(100.0, 120.0, 105.0))], CAM, REFS)
    d = json.loads(workbox_json(entries, "scan_workbox_r", 12.34567, {"tilt_deg": 0.8, "dz_mm": -19.5}))
    assert d["pose"] == "scan_workbox_r" and d["frame"] == "fr5_base_mm" and d["count"] == 2 and d["stamp"] == 12.346
    assert [i["id"] for i in d["items"]] == [0, 1]
    assert d["correction"] == {"tilt_deg": 0.8, "dz_mm": -19.5, "offset_model": "2026-11-30"}


def test_empty_workbox():
    d = json.loads(workbox_json([], "scan_workbox_r", 0.0))
    assert d["count"] == 0 and d["items"] == []


# ---- workbox_vision (키팅용 인식: find_items 는 고치지 않고 가져다 쓴다) ----
import workbox_vision as W  # noqa: E402


def test_fill_depth_holes_fills_small_gaps_only():
    d = np.full((60, 60), 500, np.uint16)
    d[28:32, 28:32] = 0                              # 작은 구멍: 주변이 충분히 있어 채운다
    d[:, :20] = 0                                    # 큰 빈 영역(주변 값 부족): 채우지 않는다
    out = W.fill_depth_holes(d)
    assert (out[28:32, 28:32] == 500).all() and (out[:, :10] == 0).all()
    assert (d[28:32, 28:32] == 0).all()              # 원본은 그대로


def test_analyze_leaves_find_items_constant_unchanged(monkeypatch):
    before = F.MIN_AREA_PX
    seen = {}

    def fake_detect(*a, **k):
        seen["during"] = F.MIN_AREA_PX
        return [], {}
    monkeypatch.setattr(F, "detect", fake_detect)
    monkeypatch.setattr(B, "correct", lambda *a, **k: type("C", (), {"cam": CAM, "tilt_deg": 0.0, "dz_mm": 0.0})())
    monkeypatch.setattr(B, "load_ref", lambda *a, **k: {})
    monkeypatch.setattr(F, "load_refs", lambda: REFS)
    W.analyze(np.zeros((1080, 1920, 3), np.uint8), np.full((1080, 1920), 500, np.uint16))
    assert seen["during"] == W.MIN_AREA_PX == 500 and F.MIN_AREA_PX == before    # 호출 동안만 낮추고 되돌린다


def test_live_view_draws_korean_labels():
    import live_workbox as L
    img = L.draw_entries(np.zeros((1080, 1920, 3), np.uint8), item_entries([item(0)], CAM, REFS), L.find_font(34), "스캔 1개")
    assert img.shape == (1080, 1920, 3) and img.any()
    assert L.label_of({"fruit": "lemon", "x": 569.2, "y": 62.7}) == "레몬 (569, 63)"


def test_two_blobs_cannot_share_one_fruit_name():
    """색 1등이 둘 다 레몬이어도, 확실한(ok) 레몬이 있으면 애매한 덩어리는 다른 재료로 짝지어진다 (2026-11-30 키위 2개 문제)."""
    refs = {"lemon": [(190.0, 120.0, 190.0)], "grape": [(100.0, 120.0, 105.0)], "kiwi": [(150.0, 110.0, 180.0)]}
    sure = item(0, "lemon", "ok", lab=(190.0, 120.0, 190.0))
    maybe = item(1, "", "uncertain", lab=(175.0, 118.0, 188.0))        # 1등 레몬에 가깝지만 레몬은 이미 ok 인 덩어리 몫
    es = item_entries([sure, maybe], CAM, refs)
    assert [e["fruit"] for e in es] == ["lemon", "kiwi"] and es[1]["status"] == "unsure"
    assert len({e["fruit"] for e in es if e["fruit"]}) == len([e for e in es if e["fruit"]])
