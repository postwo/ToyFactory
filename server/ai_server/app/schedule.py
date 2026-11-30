"""이 PC 의 일정 파일(config/schedule.yaml)에서 오늘·내일 일정을 읽는다. 물을 때마다 다시 읽는다."""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import yaml

from app.weather import DAYS

WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


class ScheduleError(RuntimeError):
    pass


class Schedule:
    def __init__(self, path: Path | None, today=date.today):
        self.path = path
        self._today = today

    def items(self, day: str = "today") -> dict:
        """반환: {"day", "configured", "items": [{"time", "title"}]}. 파일이 없으면 configured=False."""
        if day not in DAYS:
            raise ValueError(f"day 는 {DAYS} 중 하나")
        if self.path is None or not self.path.exists():
            return {"day": day, "configured": False, "items": []}
        try:
            data = yaml.safe_load(self.path.read_text(encoding="utf-8")) or {}
            target = self._today() + timedelta(days=DAYS.index(day))
            found = [
                {"time": str(item.get("time", "")), "title": str(item["title"])}
                for item in data.get("items") or []
                if self._matches(item, target)
            ]
        except (OSError, yaml.YAMLError, KeyError, AttributeError, TypeError) as exc:
            raise ScheduleError(f"일정 파일 형식 오류: {exc}") from exc
        return {"day": day, "configured": True, "items": sorted(found, key=lambda i: i["time"])}

    @staticmethod
    def _matches(item: dict, target: date) -> bool:
        """date: 그날 한 번 / every: daily, 또는 요일 목록(mon..sun)."""
        if item.get("date") is not None:
            return str(item["date"]) == target.isoformat()
        every = item.get("every")
        if every == "daily":
            return True
        return WEEKDAYS[target.weekday()] in (every or [])
