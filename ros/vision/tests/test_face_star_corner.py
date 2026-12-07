"""2026-12-03: 스타푸르트 민무늬 면인데 평행한 둘째 테두리 조각 때문에 무늬로 판단되어, 두 방향 모두 pattern 으로 멈춘 일."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "kitting"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import face_check as FC  # noqa: E402


def segs(*angs):
    return {"segs": [{"ang": a, "len": 25.0, "n": 100} for a in angs]}


def test_star_corner_only_for_angled_second_edge(monkeypatch):
    table = {"pattern_view": segs(103.2, 129.6), "plain_view": segs(13.5, 13.7), "single": segs(99.4), "wrap": segs(179.7, 26.0)}
    monkeypatch.setattr(FC.FP, "analyze", lambda p, name: table[p])
    assert FC.star_corner("pattern_view")            # 26° 꺾임: 별 모서리
    assert not FC.star_corner("plain_view")          # 평행한 둘째 조각: 모서리 아님
    assert not FC.star_corner("single")
    assert FC.star_corner("wrap")                    # 179.7° 와 26.0° 는 26.3° 차이


def test_star_pick_plain_compares_two_views(monkeypatch):
    def seg(*items):
        return {"segs": [{"ang": a, "len": 25.0, "n": n} for a, n in items]}
    table = {"pat_parallel": seg((102.8, 94), (105.1, 49)), "plain_125": seg((12.6, 125)),     # 12-03 12:49: pattern / unknown
             "pat_corner": seg((103.2, 96), (129.6, 55)), "plain_dup": seg((13.5, 107), (13.7, 44)),
             "close": seg((10.0, 100))}
    monkeypatch.setattr(FC.FP, "analyze", lambda p, name: table[p])
    assert FC.star_pick_plain("pat_parallel", "plain_125") == 1
    assert FC.star_pick_plain("plain_125", "pat_parallel") == 0
    assert FC.star_pick_plain("pat_corner", "plain_dup") == 1          # 별 모서리가 한쪽에만
    assert FC.star_pick_plain("pat_parallel", "close") is None        # 점 차이 6: 정하지 않는다


def test_star_pick_plain_uses_width_and_aspect_first(monkeypatch):
    # 12-03 13:40: 두 쪽 다 별 모서리로 보였지만 폭·가로세로는 민무늬 쪽이 둘 다 작다
    table = {"pat": {"extent": 30.2, "segs": [{"ang": 113.1, "n": 97}, {"ang": 139.6, "n": 52}]},
             "plain": {"extent": 21.8, "segs": [{"ang": 31.3, "n": 92}, {"ang": 10.8, "n": 58}]}}
    monkeypatch.setattr(FC.FP, "analyze", lambda p, name: table[p])
    monkeypatch.setattr(FC.np, "load", lambda p: {"color": p})
    monkeypatch.setattr(FC, "blob_aspect", lambda c, name: {"pat": 0.89, "plain": 0.85}[c])
    assert FC.star_pick_plain("pat", "plain") == 1 and FC.star_pick_plain("plain", "pat") == 0
