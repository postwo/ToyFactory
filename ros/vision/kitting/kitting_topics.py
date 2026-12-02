"""키팅 진행 상황을 토픽으로 알린다 (Unity 가 받아 작업박스에서 재료를 치우고 키트박스 슬롯에 놓는다).

run_kitting.py 의 step() 에서 부른다. 모두 std_msgs/String (JSON), 마지막 값 몇 개를 붙들어 둔다 (transient_local, 깊이 20).

  /kitting/picked_item   작업박스에서 재료를 집는 데 성공한 직후
      {"event": "picked", "stamp": 1234.5, "item": "grape", "target_slot": 1, "title": "꼬치 1"}
  /kitting/placed_item   키트박스 슬롯에 놓고 그리퍼를 연 직후
      {"event": "placed", "stamp": 1234.5, "item": "grape", "slot": 1, "placed_count": 1, "slot_count": 5, "title": "꼬치 1"}
  /kitting/kitbox_complete   키트박스 5번(마지막) 슬롯까지 채웠을 때 (빈 박스에서 새로 시작하면 1번 슬롯에서 다시 센다)
      {"event": "complete", "stamp": 1234.5, "complete": true, "slot_count": 5, "slots": {"1": "grape", ... "5": "kiwi"},
       "prefilled_slots": [], "title": "꼬치 1"}
  - slots: 이번 실행에서 넣은 슬롯→재료. --start-slot 으로 이어 한 경우 앞 슬롯(prefilled_slots)은 이미 차 있던 것이다.
  - stamp: 시스템 시각 [초, epoch].

토픽을 못 보내도(ROS 가 없거나 오류) 키팅은 멈추지 않는다. 한 번 실패하면 경고를 한 번만 내고 더 시도하지 않는다.
"""
from __future__ import annotations

import json
import time
from typing import Callable, Dict, List, Optional

SLOT_COUNT = 5
TOPICS = {"picked": "/kitting/picked_item", "placed": "/kitting/placed_item", "complete": "/kitting/kitbox_complete"}


def picked_json(item: str, target_slot: Optional[int], stamp: float, title: str = "") -> str:
    return json.dumps({"event": "picked", "stamp": round(stamp, 3), "item": item, "target_slot": target_slot, "title": title},
                      ensure_ascii=False)


def placed_json(item: str, slot: int, placed_count: int, stamp: float, title: str = "") -> str:
    return json.dumps({"event": "placed", "stamp": round(stamp, 3), "item": item, "slot": slot,
                       "placed_count": placed_count, "slot_count": SLOT_COUNT, "title": title}, ensure_ascii=False)


def complete_json(slots: Dict[int, str], prefilled: List[int], stamp: float, title: str = "") -> str:
    return json.dumps({"event": "complete", "stamp": round(stamp, 3), "complete": True, "slot_count": SLOT_COUNT,
                       "slots": {str(k): slots[k] for k in sorted(slots)}, "prefilled_slots": prefilled, "title": title},
                      ensure_ascii=False)


class KittingTopics:
    """picked()/placed() 를 부르면 토픽을 발행한다. publish 를 주면 ROS 대신 그것을 쓴다 (시험용)."""

    def __init__(self, enabled: bool = True, prefilled: Optional[List[int]] = None,
                 publish: Optional[Callable[[str, str], None]] = None, clock: Callable[[], float] = time.time) -> None:
        self.enabled = enabled
        self.prefilled = list(prefilled or [])
        self._publish = publish
        self._clock = clock
        self.slots: Dict[int, str] = {}
        self._node = None
        self._ctx = None
        self._pubs: dict = {}
        self._failed = False

    # ---- 발행 ----
    def _ensure_ros(self) -> bool:
        if self._node is not None:
            return True
        if self._failed:
            return False
        try:
            import rclpy
            from rclpy.context import Context
            from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
            from std_msgs.msg import String
            # 전용 컨텍스트: run_kitting 은 칸 찾기·카드 읽기에서 같은 프로세스의 기본 컨텍스트로
            # rclpy.init() / shutdown() 을 여러 번 부른다. 기본 컨텍스트를 붙들고 있으면 그쪽이
            # "Context.init() must only be called once" 로 죽는다 (2026-11-30 첫 전체 실행에서 실제로 났다).
            self._ctx = Context()
            rclpy.init(context=self._ctx)
            self._node = rclpy.create_node("kitting_events", context=self._ctx)
            qos = QoSProfile(depth=20, reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.TRANSIENT_LOCAL)
            self._pubs = {k: self._node.create_publisher(String, t, qos) for k, t in TOPICS.items()}
            self._msg = String
            return True
        except Exception as e:      # ROS 가 없거나 초기화 실패: 키팅은 계속한다
            self._failed = True
            print(f"  [토픽 꺼짐] 키팅 진행 토픽을 보낼 수 없습니다 ({type(e).__name__}: {e}). 키팅은 계속합니다.")
            return False

    def _emit(self, key: str, data: str) -> None:
        if not self.enabled:
            return
        if self._publish is not None:
            self._publish(TOPICS[key], data)
            return
        if not self._ensure_ros():
            return
        try:
            self._pubs[key].publish(self._msg(data=data))
        except Exception as e:
            self._failed = True
            print(f"  [토픽 꺼짐] 발행 실패 ({type(e).__name__}: {e}). 키팅은 계속합니다.")
            return
        print(f"  [토픽] {TOPICS[key]} {data}")

    # ---- 사건 ----
    def picked(self, item: str, target_slot: Optional[int] = None, title: str = "") -> None:
        self._emit("picked", picked_json(item, target_slot, self._clock(), title))

    def placed(self, item: str, slot: int, title: str = "") -> bool:
        """슬롯에 놓았다. 마지막(5번) 슬롯이면 적재 완료도 발행하고 True 를 돌려준다."""
        if slot == 1:                   # 빈 키트박스에서 새로 시작 (나중 꼬치) → 다시 센다
            self.slots = {}
        self.slots[slot] = item
        count = len(self.slots) + len(self.prefilled)
        self._emit("placed", placed_json(item, slot, count, self._clock(), title))
        if slot == SLOT_COUNT:
            self._emit("complete", complete_json(self.slots, self.prefilled, self._clock(), title))
            return True
        return False

    def close(self) -> None:
        if self._node is None:
            return
        try:
            import rclpy
            time.sleep(0.3)             # 마지막 메시지가 나갈 시간
            self._node.destroy_node()
            rclpy.shutdown(context=self._ctx)
        except Exception:
            pass
        self._node = None
