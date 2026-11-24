"""스킬 실행 인터페이스. 상태 머신과 분리해서, 나중에 RL 정책이나 실제 제어(ExecuteSkill 액션)로 바꿔도
같은 인터페이스(입력: 스킬 이름·대상, 출력: 성공/실패와 오차)를 쓴다.

스킬 이름: detect_box, open_lid, close_lid, scan, pick, reinspect, insert_skewer, move_named
"""
import threading
import time
from dataclasses import dataclass
from typing import Protocol


@dataclass
class SkillResult:
    ok: bool
    cancelled: bool = False       # 인터록·일시정지로 중간에 멈춤 (실패가 아니다)
    error_mm: float | None = None
    reason: str = ''


class SkillRunner(Protocol):
    available: bool

    def run(self, skill: str, target: str, cancel: threading.Event, timeout_s: float) -> SkillResult:
        """스킬을 실행하고 끝나면 돌아온다. cancel 이 켜지면 가능한 빨리 멈추고 cancelled=True 를 돌려준다."""
        ...


class MockSkillRunner:
    """가짜 스킬: 정해진 시간만 기다리고 성공한다. 단계별 실패 주입을 지원한다."""
    available = True

    def __init__(self, duration_s: float = 0.3, errors_mm: dict[str, float] | None = None) -> None:
        self.duration_s = duration_s
        self._errors = errors_mm or {}
        self._inject: dict[str, list[str]] = {}   # 스킬 → 앞으로 낼 실패 사유 목록
        self._lock = threading.Lock()
        self.calls: list[tuple[str, str]] = []

    def inject_failure(self, skill: str, count: int = 1, reason: str = 'injected') -> None:
        with self._lock:
            self._inject.setdefault(skill, []).extend([reason] * count)

    def run(self, skill: str, target: str, cancel: threading.Event, timeout_s: float) -> SkillResult:
        with self._lock:
            self.calls.append((skill, target))
        end = time.monotonic() + min(self.duration_s, timeout_s)
        while time.monotonic() < end:
            if cancel.is_set():
                return SkillResult(False, cancelled=True, reason='cancelled')
            time.sleep(0.01)
        if self.duration_s > timeout_s:
            return SkillResult(False, reason='timeout')
        with self._lock:
            queue = self._inject.get(skill)
            if queue:
                return SkillResult(False, error_mm=self._errors.get(skill), reason=queue.pop(0))
        return SkillResult(True, error_mm=self._errors.get(skill))


class UnavailableSkillRunner:
    """실제 제어(glr_control, 8단계)가 연결되기 전의 자리. 주문 시작을 거부하게 한다."""
    available = False

    def run(self, skill: str, target: str, cancel: threading.Event, timeout_s: float) -> SkillResult:
        return SkillResult(False, reason='실제 스킬 실행기가 아직 연결되지 않음 (8단계)')
