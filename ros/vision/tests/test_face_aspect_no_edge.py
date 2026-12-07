"""2026-12-04 저녁: 파인애플 rz -65.0 (민무늬 정면) 사진에서 앞 테두리를 못 찾아 가로/세로 판단도 남지 않았고,
rz -155.0 (무늬 정면, 가로/세로 0.95) 과 비교하지 못해 FACE_UNDECIDED 로 멈춘 일."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "kitting"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import face_check as FC  # noqa: E402
import run_kitting as R  # noqa: E402


def fake(monkeypatch, table):
    """사진 이름 → (앞 테두리 조각들, 가로/세로)."""
    monkeypatch.setattr(FC.FP, "analyze", lambda p, name: {"segs": table[p][0]})
    monkeypatch.setattr(FC.np, "load", lambda p: {"color": p})
    monkeypatch.setattr(FC, "blob_aspect", lambda color, name: table[color][1])


def test_no_edge_keeps_aspect_verdict_but_stays_unknown(monkeypatch):
    fake(monkeypatch, {"plain_no_edge": ([], 0.73)})
    verdict, feat = FC.classify("plain_no_edge", "pineapple")
    assert verdict == "unknown"                      # 한 장만으로는 정하지 않는다
    assert feat["by_aspect"] == "plain" and feat["segs"] == 0


def test_pair_with_missing_edge_follows_opposite_aspects(monkeypatch):
    fake(monkeypatch, {
        "rz_m65": ([], 0.73),                                         # 민무늬 정면, 테두리 못 찾음
        "rz_m155": ([{"ang": 0.0, "len": 27.2, "n": 162}], 0.95),     # 무늬 정면 (가로/세로 무늬, 테두리 민무늬로 엇갈림)
        "also_plain": ([], 0.76),
        "too_wide": ([], 1.6),                                        # 덩어리가 합쳐진 사진
    })
    assert R._aspect_pick("pineapple", "rz_m65", "rz_m155") == 0
    assert R._aspect_pick("pineapple", "rz_m155", "rz_m65") == 1
    assert R._aspect_pick("pineapple", "rz_m65", "also_plain") is None   # 둘 다 민무늬면 정하지 않는다
    assert R._aspect_pick("pineapple", "too_wide", "rz_m155") is None    # 믿을 수 없는 사진은 판단 없음
