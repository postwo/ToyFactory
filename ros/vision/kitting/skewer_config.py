"""kitting_skewer.py·skewer_link.py 설정 (skewer.yaml). 값은 파일에만 두고 코드에는 쓰지 않는다."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import yaml

DEFAULT_FILE = Path(__file__).resolve().parent / "skewer.yaml"
VISION = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class SkewerConfig:
    domain: int
    travel_vel: int
    leave_kitbox: tuple
    retreat: tuple
    back_to_kitbox: tuple
    server_visible_s: float
    station_arrive_s: float
    limo_home_s: float
    topic_arm_clear: str
    topic_start: str
    topic_limo_home: str
    card_state: Path
    rounds: int = 1

    @classmethod
    def load(cls, path: Optional[Path] = None) -> "SkewerConfig":
        raw = yaml.safe_load(Path(path or os.environ.get("SKEWER_CONFIG") or DEFAULT_FILE).read_text(encoding="utf-8"))
        return cls(
            domain=int(os.environ.get("GLR_STATE_DOMAIN", raw["domain"])), travel_vel=int(raw["travel_vel"]),
            leave_kitbox=tuple(raw["routes"]["leave_kitbox"]), retreat=tuple(raw["routes"]["retreat"]),
            back_to_kitbox=tuple(raw["routes"]["back_to_kitbox"]),
            server_visible_s=float(raw["timeouts_s"]["server_visible"]), station_arrive_s=float(raw["timeouts_s"]["station_arrive"]),
            limo_home_s=float(raw["timeouts_s"]["limo_home"]),
            topic_arm_clear=raw["topics"]["arm_clear"], topic_start=raw["topics"]["start"], topic_limo_home=raw["topics"]["limo_home"],
            card_state=VISION / raw["card_state"], rounds=int(raw.get("rounds", 1)))
