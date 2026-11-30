"""오늘·내일 날씨 (Open-Meteo, 키 없음, 비상업 무료). 도시를 말하면 같은 서비스의 지명 검색으로 좌표를 찾는다.

보내는 것은 좌표와 말한 도시 이름뿐이다. 잠시 동안은 받은 값을 다시 쓴다.
"""
from __future__ import annotations

import time

import httpx

DAYS = ("today", "tomorrow")
# WMO 날씨 코드 → 말로 할 표현
CONDITIONS = {
    0: "맑음", 1: "대체로 맑음", 2: "구름 조금", 3: "흐림", 45: "안개", 48: "안개",
    51: "약한 이슬비", 53: "이슬비", 55: "강한 이슬비", 56: "어는 이슬비", 57: "어는 이슬비",
    61: "약한 비", 63: "비", 65: "강한 비", 66: "어는 비", 67: "어는 비",
    71: "약한 눈", 73: "눈", 75: "많은 눈", 77: "싸락눈",
    80: "소나기", 81: "소나기", 82: "강한 소나기", 85: "소낙눈", 86: "강한 소낙눈",
    95: "천둥번개", 96: "우박을 동반한 천둥번개", 99: "우박을 동반한 천둥번개",
}


class WeatherError(RuntimeError):
    pass


def fetch_json(url: str, params: dict, timeout_s: float) -> dict:
    response = httpx.get(url, params=params, timeout=timeout_s)
    response.raise_for_status()
    return response.json()


class Weather:
    def __init__(self, cfg: dict, fetch=fetch_json, clock=time.monotonic):
        self.cfg = cfg
        self.enabled = bool(cfg.get("enabled"))
        self._fetch, self._clock = fetch, clock   # 시험에서 가짜를 끼운다
        self._cache: dict[tuple, tuple[float, dict]] = {}

    def report(self, day: str = "today", place: str | None = None, label: str | None = None) -> dict:
        """place: 지명 검색에 쓸 도시 이름(없으면 설정한 지역), label: 말로 할 이름.

        반환: {"found", "place", "day", "condition", "now_c"|None, "min_c", "max_c", "rain_percent"}.
        도시를 못 찾으면 {"found": False, "place", "day"}.
        """
        if day not in DAYS:
            raise ValueError(f"day 는 {DAYS} 중 하나")
        if not self.enabled:
            raise WeatherError("날씨가 꺼져 있음 (voice.weather.enabled)")
        place = (place or "").strip()
        if place:
            where = self._locate(place, (label or "").strip() or place)
            if where is None:
                return {"found": False, "place": (label or "").strip() or place, "day": day}
        else:
            where = (self.cfg["latitude"], self.cfg["longitude"], self.cfg.get("place", ""))
        latitude, longitude, name = where
        data = self._forecast(latitude, longitude)
        try:
            daily, i = data["daily"], DAYS.index(day)
            code = int(data["current"]["weather_code"] if day == "today" else daily["weather_code"][i])
            return {
                "found": True,
                "place": name,
                "day": day,
                "condition": CONDITIONS.get(code, "알 수 없음"),
                "now_c": round(data["current"]["temperature_2m"]) if day == "today" else None,
                "min_c": round(daily["temperature_2m_min"][i]),
                "max_c": round(daily["temperature_2m_max"][i]),
                "rain_percent": daily["precipitation_probability_max"][i],
            }
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise WeatherError(f"날씨 응답 형식 오류: {exc}") from exc

    def _locate(self, place: str, label: str) -> tuple | None:
        """도시 이름 → (위도, 경도, 말로 할 이름). 같은 이름이 여럿이면 검색 순위가 가장 높은 곳."""
        data = self._cached(("place", place.lower()), self.cfg["geocode_url"],
                            {"name": place, "count": 1, "language": "ko", "format": "json"})
        results = data.get("results") or []
        if not results:
            return None
        try:
            found = results[0]
            country = found.get("country", "")
            # 나라 밖의 도시는 어느 나라인지 함께 말한다
            name = label if not country or country == self.cfg.get("home_country") or country == label else f"{country} {label}"
            return found["latitude"], found["longitude"], name
        except (KeyError, TypeError) as exc:
            raise WeatherError(f"지명 응답 형식 오류: {exc}") from exc

    def _forecast(self, latitude: float, longitude: float) -> dict:
        return self._cached(("forecast", latitude, longitude), self.cfg["url"], {
            "latitude": latitude, "longitude": longitude, "timezone": "auto",
            "forecast_days": len(DAYS), "current": "temperature_2m,weather_code",
            "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
        })

    def _cached(self, key: tuple, url: str, params: dict) -> dict:
        hit = self._cache.get(key)
        if hit and self._clock() - hit[0] < float(self.cfg.get("cache_s", 600)):
            return hit[1]
        try:
            data = self._fetch(url, params, float(self.cfg.get("timeout_s", 8)))
        except (httpx.HTTPError, OSError, ValueError) as exc:
            raise WeatherError(f"날씨를 받지 못함: {exc}") from exc
        self._cache[key] = (self._clock(), data)
        return data
