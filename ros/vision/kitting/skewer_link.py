"""FR5 쪽이 중앙서버(skewer_relay.py)와 주고받는 토픽 (도메인 1, std_msgs/String JSON).

  보냄 /skewer/arm_clear  {"phase": "kitting" | "skewer" | "abort"}
  받음 /skewer/start      LIMO 가 정차했다
  받음 /skewer/limo_home  LIMO 가 출발선에 돌아왔다
서버가 늦게 보이면 보낸 메시지를 잃을 수 있어, 받는 쪽(서버)이 보일 때까지 기다린 뒤에 보낸다.
"""
from __future__ import annotations

import json
import time
from typing import Optional, Protocol

from domain_node import DomainNode
from skewer_config import SkewerConfig


class ServerLink(Protocol):
    """키팅-꼬치 실행이 서버에 기대는 것. 시험에서는 가짜로 바꿔 끼운다. topic 은 받는 토픽 이름(설정의 topic_start 등)."""

    def send_arm_clear(self, phase: str, round_no: int = 1) -> None: ...

    def wait(self, topic: str, timeout_s: float) -> Optional[dict]: ...

    def close(self) -> None: ...


def parse_json(text: str) -> dict:
    try:
        body = json.loads(text)
        return body if isinstance(body, dict) else {}
    except ValueError:
        return {}


class SkewerLink:
    def __init__(self, config: Optional[SkewerConfig] = None) -> None:
        self._config = config or SkewerConfig.load()
        self._node = DomainNode("skewer_link", self._config.domain)
        self._arm_clear = self._node.publisher(self._config.topic_arm_clear)
        self._inbox: dict[str, list[dict]] = {self._config.topic_start: [], self._config.topic_limo_home: []}
        for topic, box in self._inbox.items():
            self._node.subscribe(topic, lambda text, box=box: box.append(parse_json(text)))

    def send_arm_clear(self, phase: str, round_no: int = 1) -> None:
        if not self._node.wait_for_subscribers(self._arm_clear, self._config.server_visible_s):
            raise RuntimeError(f"중앙서버가 {self._config.topic_arm_clear} 를 받고 있지 않습니다 (메인 서버가 꺼져 있거나 도메인이 다릅니다)")
        for box in self._inbox.values():       # 이전 알림은 버린다
            box.clear()
        self._arm_clear.publish(json.dumps({"phase": phase, "round": round_no, "stamp": time.time()}))
        self._node.spin(0.3)

    def wait(self, topic: str, timeout_s: float) -> Optional[dict]:
        end = time.monotonic() + timeout_s
        while time.monotonic() < end:
            if self._inbox[topic]:
                return self._inbox[topic].pop(0)
            self._node.spin(0.2)
        return None

    def close(self) -> None:
        self._node.close()
