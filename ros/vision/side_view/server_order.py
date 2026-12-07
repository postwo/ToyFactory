"""꼬챙이 순서를 메인 서버의 주문으로 관리한다: 토톡에서 바꾼 순서를 과일을 집기 직전마다 다시 받는다.

POST /orders/external 로 주문을 만들고, 과일마다 /orders/{id}/next 로 다음 과일을 받는다 (받은 과일부터는 순서를 못 바꾼다).
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from typing import Callable, Optional

URL_ENV, DEFAULT_URL = "GLR_MAIN_SERVER_URL", "http://127.0.0.1:8000"
TIMEOUT_S, TRIES, RETRY_WAIT_S = 3.0, 3, 1.0


class OrderLost(RuntimeError):
    """다음 과일을 서버에서 확인하지 못했다. 바뀐 순서를 놓칠 수 있어 계속하지 않는다."""


def _post(path: str, body: dict) -> dict:
    url = os.environ.get(URL_ENV, DEFAULT_URL).rstrip("/") + path
    request = urllib.request.Request(url, json.dumps(body).encode(), {"Content-Type": "application/json"}, method="POST")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(request, timeout=TIMEOUT_S) as response:
        return json.loads(response.read())


class ServerOrder:
    def __init__(self, order_id: str, fruits: list, post: Callable[[str, dict], dict] = _post) -> None:
        self.id, self._left, self._post = order_id, list(fruits), post
        self._taken = 0

    @classmethod
    def open(cls, fruits: list, post: Callable[[str, dict], dict] = _post) -> Optional["ServerOrder"]:
        """주문을 만든다. 못 만들면 None (받은 순서 그대로 꽂는다. 서버에 주문이 없어 토톡도 순서를 바꾸지 못한다)."""
        try:
            return cls(post("/orders/external", {"fruits": list(fruits)})["id"], fruits, post)
        except (OSError, ValueError, KeyError) as e:
            print(f"[주의] 메인 서버에 주문을 만들지 못했습니다 ({e}). 받은 순서대로 꽂습니다. 토톡으로 순서를 바꿀 수 없습니다.")
            return None

    def next(self, sleep: Callable[[float], None] = time.sleep) -> Optional[str]:
        """다음에 꽂을 과일. 다 받았으면 None. 서버에 같은 번호를 다시 물으면 같은 과일을 준다 (재시도해도 건너뛰지 않는다)."""
        if not self._left:
            return None
        for attempt in range(TRIES):
            try:
                name = self._post(f"/orders/{self.id}/next", {"taken": self._taken})["fruit"]
                break
            except urllib.error.HTTPError as e:
                raise OrderLost(f"메인 서버가 다음 과일을 주지 않습니다 (HTTP {e.code})") from e
            except (OSError, ValueError, KeyError) as e:
                if attempt == TRIES - 1:
                    raise OrderLost(f"메인 서버에서 다음 과일을 받지 못했습니다: {e}") from e
                sleep(RETRY_WAIT_S)
        if name not in self._left:
            raise OrderLost(f"메인 서버가 남은 과일에 없는 것을 줬습니다: {name} (남은 것 {self._left})")
        self._left.remove(name)
        self._taken += 1
        return name

    def close(self, ok: bool, reason: str = "") -> None:
        """끝남을 알린다. 알리지 못해도 팔 작업에는 영향이 없다."""
        try:
            self._post(f"/orders/{self.id}/close", {"ok": ok, "reason": reason[:200]})
        except (OSError, ValueError) as e:
            print(f"[주의] 메인 서버 주문을 닫지 못했습니다: {e}")
