from types import SimpleNamespace

import pytest

import json

from glr_card_reader.logic import Vote, card_page_json, confidence, order_fields


def res(card='card_20_b', ok=True, method='color', inliers=0, runner=0, ratio=0.0):
    return SimpleNamespace(card=card, confident=ok, method=method, inliers=inliers, runner_up_inliers=runner,
                           color_ratio=ratio,
                           first=['blueberry', 'pineapple', 'grape', 'lemon', 'dragonfruit'],
                           second=['kiwi', 'watermelon', 'orange', 'strawberry', 'starfruit'])


def test_confidence_ramps():
    assert confidence(res(ok=False), 1.5, 1.3) == 0.0
    assert confidence(res(ratio=1.3), 1.5, 1.3) == pytest.approx(0.5)       # 색 대조 기준선
    assert confidence(res(ratio=2.5), 1.5, 1.3) == pytest.approx(1.0)
    assert 0.5 < confidence(res(ratio=1.68), 1.5, 1.3) < 1.0
    assert confidence(res(method='sift', inliers=30, runner=20), 1.5, 1.3) == pytest.approx(0.5)  # 비율 1.5
    assert confidence(res(method='sift', inliers=39, runner=9), 1.5, 1.3) == pytest.approx(1.0)


def test_vote_needs_same_card_and_rejects_conflict():
    v = Vote(3)
    for _ in range(2):
        v.add(res(), 0.8)
    v.add(res(ok=False), 0.0)
    assert not v.done
    v.add(res(), 0.9)
    assert v.done and v.winner()[1] == 0.9
    v.add(res(card='card_17_b'), 0.9)
    assert v.conflict and not v.done


def test_order_fields_skewer_and_order_kept():
    f1 = order_fields(res(), 1)
    assert f1['fruits'][0] == 'blueberry' and f1['other_fruits'][0] == 'kiwi'   # 막대기 쪽 그대로 (뒤집지 않음)
    f2 = order_fields(res(), 2)
    assert f2['fruits'] == f1['other_fruits'] and f2['other_fruits'] == f1['fruits'] and f2['skewer'] == 2
    with pytest.raises(ValueError):
        order_fields(res(), 3)


def test_card_page_json_has_card_id_for_unity():
    info = dict(order_fields(res(), 1), confidence=0.87)
    d = json.loads(card_page_json(info, 1234.56789))
    assert d == {'card_id': 'card_20_b', 'skewer': 1, 'confidence': 0.87, 'stamp': 1234.568}
