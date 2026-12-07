"""키팅이 어디까지 갔는지의 기록. 중간에 멈춘 키팅을 대시보드 [재개] 로 남은 재료부터 이어 하는 데 쓴다.

run_kitting 이 칸 하나를 넣을 때마다 남긴다. 새 카드를 읽기 시작하면 지운다 (옛 기록으로 이어 하지 않게).
키팅 뒤 단계(LIMO 이동, 꼬치)는 기록하지 않는다: 그 단계의 이어 하기는 아직 없다.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Optional

NAME = "progress.json"
MAX_AGE_S = 2 * 3600.0                      # 오래된 기록은 그 사이 박스·재료가 바뀌었을 수 있다


def path_in(results_dir: Path) -> Path:
    return Path(results_dir) / NAME


def load(path: Path) -> Optional[dict]:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _save(path: Path, data: dict) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def clear(path: Path) -> None:
    Path(path).unlink(missing_ok=True)


def begin(path: Path, number: int, items: list, slots: list, card_read_at: str, now: float) -> None:
    _save(path, {"round": number, "items": list(items), "slots": list(slots), "placed": [], "card_read_at": card_read_at, "time": now})


def placed(path: Path, item: str, now: float) -> None:
    data = load(path)
    if data and item in data["items"] and item not in data["placed"]:
        data["placed"].append(item)
        data["time"] = now
        _save(path, data)


def remaining(data: dict) -> list:
    """남은 (재료, 칸). 처음 정한 순서와 칸 그대로."""
    return [(item, slot) for item, slot in zip(data["items"], data["slots"]) if item not in data["placed"]]


def done_slots(data: dict) -> list:
    return [(item, slot) for item, slot in zip(data["items"], data["slots"]) if item in data["placed"]]


def refusal(data: Optional[dict], card_read_at: Optional[str], now: float) -> Optional[str]:
    """이어 할 수 없는 이유. 할 수 있으면 None."""
    if not data:
        return "이어 할 키팅 기록이 없습니다. [시작]으로 처음부터 하세요"
    if not remaining(data):
        return "키팅은 끝난 상태입니다. 키팅 뒤 단계(LIMO·꼬치)의 이어 하기는 아직 없습니다"
    if data.get("card_read_at") != card_read_at:
        return "기록이 지금 카드의 것이 아닙니다. [시작]으로 처음부터 하세요"
    if now - float(data.get("time", 0)) > MAX_AGE_S:
        return "멈춘 지 2시간이 넘었습니다. 키트박스를 비우고 [시작]으로 처음부터 하세요"
    return None
