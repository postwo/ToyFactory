"""키트박스 구역의 박스 유무 판정 (kit_transfer/box_presence.py).

합성 프레임을 쓰므로 카메라가 필요 없다.
"""
import numpy as np
import pytest

from kit_transfer import WHOLE_FRAME, BoxPresence, BoxPresenceConfig, SceneObservation, zone_patch
from kit_transfer.zones import KIT_BOX
from kit_synthetic import ZONES

H, W = 480, 640


def blank(level=100):
    return np.full((H, W, 3), level, np.uint8)


def _rect(frame, zone, fill, shrink=0.3):
    """구역 안쪽 일부를 다른 밝기로 칠한다 (박스를 흉내)."""
    x0, x1 = int(zone.x0 * W), int(zone.x1 * W)
    y0, y1 = int(zone.y0 * H), int(zone.y1 * H)
    mx, my = int((x1 - x0) * shrink), int((y1 - y0) * shrink)
    frame[y0 + my:y1 - my, x0 + mx:x1 - mx] = fill
    return frame


def with_box(level=100, contrast=80):
    """밝기를 올릴 때는 배경과 박스를 함께 올린다 (조명이 고르게 밝아진 상황)."""
    return _rect(blank(level), ZONES[KIT_BOX], min(255, level + contrast))


def box_gone(level=100):
    return blank(level)


def feed(p, frame, n, hand_in_zone=False):
    for _ in range(n):
        out = p.update(frame, hand_in_zone)
    return out


# ---- 기준 ----

def test_기준이_없으면_판단하지_않는다():
    p = BoxPresence(ZONES)
    assert p.armed is False
    assert p.update(with_box()) is None
    assert p.present is None


def test_기준을_찍으면_박스가_있는_상태로_시작한다():
    p = BoxPresence(ZONES).arm(with_box())
    assert p.armed is True
    assert p.present is True


def test_disarm_하면_다시_판단_불가():
    p = BoxPresence(ZONES).arm(with_box())
    p.disarm()
    assert p.armed is False
    assert p.update(with_box()) is None


# ---- 판정 ----

def test_그대로면_박스가_있다():
    p = BoxPresence(ZONES).arm(with_box())
    assert feed(p, with_box(), 10) is True
    assert p.change_ratio == pytest.approx(0.0, abs=1e-9)


def test_박스가_사라지면_없다고_본다():
    p = BoxPresence(ZONES).arm(with_box())
    assert feed(p, box_gone(), 5) is False


def test_확정_프레임_수를_채워야_바뀐다():
    cfg = BoxPresenceConfig(confirm_frames=4)
    p = BoxPresence(ZONES, cfg).arm(with_box())
    assert feed(p, box_gone(), 3) is True      # 아직 모자람
    assert p.update(box_gone()) is False       # 4번째에 바뀜


def test_한_프레임_튀는_것에는_안_넘어간다():
    p = BoxPresence(ZONES).arm(with_box())
    p.update(box_gone())                       # 1회 튐
    assert feed(p, with_box(), 3) is True


# ---- 흔들리지 않아야 하는 것 ----

def test_조명이_고르게_밝아지거나_어두워져도_그대로다():
    # 밝기 보정이 더해지는 차이는 지운다. 대비까지 달라지는 변화는 못 지우므로
    # 실제 작업대에서는 조명을 고정하는 편이 낫다
    p = BoxPresence(ZONES).arm(with_box(level=100))
    assert feed(p, with_box(level=160), 5) is True   # 밝아짐
    assert feed(p, with_box(level=40), 5) is True    # 어두워짐


def test_구역_밖이_바뀌는_것은_상관없다():
    from kit_transfer.zones import LIMO_LOAD
    p = BoxPresence(ZONES).arm(with_box())
    moved = _rect(with_box(), ZONES[LIMO_LOAD], 20)   # LIMO 적재 구역만 바꿈
    assert feed(p, moved, 5) is True


def test_손이_구역을_가리는_동안은_직전_판단을_유지한다():
    p = BoxPresence(ZONES).arm(with_box())
    assert feed(p, box_gone(), 10, hand_in_zone=True) is True   # 손 때문에 달라 보여도 유지
    assert feed(p, box_gone(), 5) is False                      # 손이 빠지면 판단


# ---- 전달 추적에 넘기기 ----

def test_scene_은_SceneObservation_을_준다():
    p = BoxPresence(ZONES).arm(with_box())
    s = p.scene()
    assert isinstance(s, SceneObservation) and s.box_in_kit_zone is True
    feed(p, box_gone(), 5)
    assert p.scene().box_in_kit_zone is False


def test_기준이_없으면_있다고_본다():
    # 모르는 상태에서 LIMO 를 출발시키는 것보다 막는 쪽이 안전하다
    assert BoxPresence(ZONES).scene().box_in_kit_zone is True


# ---- LIMO 적재함 (기준 사진이 '빈 모습'이라 판단이 뒤집힌다) ----

def deck_with_box(level=100, contrast=80):
    """화각을 적재함 위로 좁힌 판. 화면 전체가 적재함이고 가운데에 박스가 올라와 있다."""
    return _rect(blank(level), WHOLE_FRAME, min(255, level + contrast))


def test_적재함은_빈_모습을_기준으로_찍어_박스가_생긴_것을_본다():
    p = BoxPresence.limo_deck().arm(blank())
    assert p.present is False           # 기준이 빈 적재함이므로 출발은 '없음'
    assert feed(p, deck_with_box(), 3) is True


def test_적재함에서_박스를_내리면_다시_없음이_된다():
    p = BoxPresence.limo_deck().arm(blank())
    feed(p, deck_with_box(), 3)
    assert feed(p, blank(), 3) is False


def test_적재함도_손이_가리는_동안은_판단을_멈춘다():
    p = BoxPresence.limo_deck().arm(blank())
    assert feed(p, deck_with_box(), 5, hand_in_zone=True) is False


def test_적재함_기준이_없으면_막는_쪽으로_나온다():
    """막는 쪽이 서로 반대다. 키트박스 구역은 '박스가 그대로'(True), 적재함은 '안 올라옴'(False)."""
    assert BoxPresence.limo_deck().scene().box_on_limo_deck is False
    assert BoxPresence(ZONES).scene().box_in_kit_zone is True


def test_적재함_판단은_키트박스_칸을_건드리지_않는다():
    p = BoxPresence.limo_deck().arm(blank())
    feed(p, deck_with_box(), 3)
    s = p.scene()
    assert s.box_on_limo_deck is True
    assert s.box_in_kit_zone is True        # 기본값 그대로. 두 판단이 섞이면 안 된다


def test_키트박스_구역_판단에는_적재함_칸이_없다():
    p = BoxPresence(ZONES).arm(with_box())
    assert p.scene().box_on_limo_deck is None   # None = 정보 없음


# ---- 입력 검증 ----

def test_흑백_이미지도_받는다():
    gray = np.full((H, W), 100, np.uint8)
    p = BoxPresence(ZONES).arm(gray)
    assert feed(p, gray, 3) is True


def test_이미지가_아니면_거부한다():
    p = BoxPresence(ZONES)
    for bad in (np.zeros(0), np.zeros((4, 4, 3, 2))):
        with pytest.raises(ValueError):
            zone_patch(bad, ZONES[KIT_BOX], 32)


def test_구역이_격자보다_작으면_거부한다():
    tiny = np.full((20, 20, 3), 100, np.uint8)
    with pytest.raises(ValueError):
        zone_patch(tiny, ZONES[KIT_BOX], 32)


def test_설정이_말이_안_되면_거부한다():
    for kw in ({"grid": 1}, {"change_ratio": 0}, {"change_ratio": 1.5},
               {"pixel_threshold": -1}, {"confirm_frames": 0}):
        with pytest.raises(ValueError):
            BoxPresenceConfig(**kw)
