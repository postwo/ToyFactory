"""웹캠 화면 구역 판정.

좌표는 화면 비율 0~1 이라 해상도가 바뀌어도 그대로 쓸 수 있다.
개정안에서 구역은 키트박스 구역과 LIMO 적재 구역 둘뿐이다. 명령 구역은 빠졌다.
"""
import os
from dataclasses import dataclass

KIT_BOX = "kit_box"
LIMO_LOAD = "limo_load"
DEFAULT_PATH = os.path.join(os.path.dirname(__file__), "zones.yaml")


class ZoneError(ValueError):
    """구역 설정이 잘못됨."""


@dataclass(frozen=True)
class Zone:
    name: str
    label: str
    x0: float
    y0: float
    x1: float
    y1: float

    def __post_init__(self):
        for v in (self.x0, self.y0, self.x1, self.y1):
            if not 0.0 <= v <= 1.0:
                raise ZoneError("{}: 좌표는 0~1 비율이어야 합니다 ({}).".format(self.name, v))
        if self.x0 >= self.x1 or self.y0 >= self.y1:
            raise ZoneError("{}: x0<x1, y0<y1 이어야 합니다.".format(self.name))

    def contains(self, x, y):
        """경계선 위는 안쪽으로 본다."""
        return self.x0 <= x <= self.x1 and self.y0 <= y <= self.y1

    def overlaps(self, other):
        return self.x0 < other.x1 and other.x0 < self.x1 and self.y0 < other.y1 and other.y0 < self.y1


class Zones:
    """구역 모음. 한 점이 어느 구역에 있는지 알려 준다."""

    def __init__(self, zones):
        self._zones = {z.name: z for z in zones}
        missing = {KIT_BOX, LIMO_LOAD} - set(self._zones)
        if missing:
            raise ZoneError("없는 구역: {}".format(", ".join(sorted(missing))))
        names = list(self._zones)
        for i, a in enumerate(names):
            for b in names[i + 1:]:
                if self._zones[a].overlaps(self._zones[b]):
                    raise ZoneError("구역이 겹칩니다: {} 와 {}".format(a, b))

    def __getitem__(self, name):
        return self._zones[name]

    def __len__(self):
        return len(self._zones)

    @property
    def names(self):
        return list(self._zones)

    def which(self, x, y):
        """점이 속한 구역 이름. 어느 구역에도 없으면 None."""
        for name, zone in self._zones.items():
            if zone.contains(x, y):
                return name
        return None

    def gap_x(self):
        """키트박스 구역과 LIMO 적재 구역 사이의 가로 간격 (화면 비율)."""
        a, b = self._zones[KIT_BOX], self._zones[LIMO_LOAD]
        left, right = (a, b) if a.x1 <= b.x0 else (b, a)
        return max(0.0, right.x0 - left.x1)

    @classmethod
    def from_dict(cls, data):
        raw = data.get("zones") if isinstance(data, dict) else None
        if not raw:
            raise ZoneError("'zones' 항목이 없습니다.")
        zones = []
        for name, v in raw.items():
            try:
                zones.append(Zone(name, v.get("label", name),
                                  float(v["x0"]), float(v["y0"]), float(v["x1"]), float(v["y1"])))
            except (KeyError, TypeError) as e:
                raise ZoneError("{} 구역 설정이 모자랍니다 ({}).".format(name, e)) from e
        return cls(zones)

    @classmethod
    def load(cls, path=None):
        """zones.yaml 읽기. PyYAML 이 필요하다."""
        path = path or DEFAULT_PATH
        try:
            import yaml
        except ImportError as e:
            raise ZoneError("PyYAML 이 필요합니다 (pip install pyyaml).") from e
        if not os.path.exists(path):
            raise ZoneError("{} 가 없습니다.".format(path))
        with open(path, encoding="utf-8") as f:
            return cls.from_dict(yaml.safe_load(f))
