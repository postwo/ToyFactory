"""구역 판정."""
import pytest

from kit_transfer import KIT_BOX, LIMO_LOAD, ZoneError, Zones
from kit_synthetic import KIT_CENTER, LIMO_CENTER, BETWEEN, OUTSIDE, ZONES


def test_점이_속한_구역을_찾는다():
    assert ZONES.which(*KIT_CENTER) == KIT_BOX
    assert ZONES.which(*LIMO_CENTER) == LIMO_LOAD


def test_구역_사이_빈_간격은_어느_구역도_아니다():
    assert ZONES.which(*BETWEEN) is None
    assert ZONES.which(*OUTSIDE) is None


def test_경계선_위는_안쪽으로_본다():
    assert ZONES.which(0.58, 0.55) == KIT_BOX
    assert ZONES.which(0.95, 0.95) == KIT_BOX


def test_구역_사이에_손_하나_정도_간격이_있다():
    # 계획안: "구역 사이에는 손 하나 정도의 빈 간격을 둔다"
    assert ZONES.gap_x() >= 0.10


def test_명령_구역은_없다():
    # 개정안에서 빠졌다. 정지·재개는 버튼이 맡는다
    assert sorted(ZONES.names) == [KIT_BOX, LIMO_LOAD]


def test_좌표가_비율_밖이면_거부한다():
    with pytest.raises(ZoneError):
        Zones.from_dict({"zones": {
            "kit_box": {"x0": 0.0, "y0": 0.0, "x1": 1.5, "y1": 1.0},
            "limo_load": {"x0": 0.6, "y0": 0.0, "x1": 0.9, "y1": 1.0}}})


def test_구역이_겹치면_거부한다():
    with pytest.raises(ZoneError):
        Zones.from_dict({"zones": {
            "kit_box": {"x0": 0.0, "y0": 0.5, "x1": 0.6, "y1": 1.0},
            "limo_load": {"x0": 0.5, "y0": 0.5, "x1": 1.0, "y1": 1.0}}})


def test_구역이_모자라면_거부한다():
    with pytest.raises(ZoneError):
        Zones.from_dict({"zones": {"kit_box": {"x0": 0.0, "y0": 0.5, "x1": 0.4, "y1": 1.0}}})


def test_yaml_파일이_코드와_같은_구역을_준다():
    yaml = pytest.importorskip("yaml")  # noqa: F841
    loaded = Zones.load()
    assert sorted(loaded.names) == [KIT_BOX, LIMO_LOAD]
    assert loaded.which(*KIT_CENTER) == KIT_BOX
    assert loaded.which(*LIMO_CENTER) == LIMO_LOAD
