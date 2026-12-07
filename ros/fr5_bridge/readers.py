"""Fairino SDK 응답을 ROS 로 보낼 값으로 바꾼다 (ROS 없이 시험할 수 있다, 읽기 전용)."""
import math

JOINT_COUNT = 6


class ReadError(Exception):
    """SDK 호출이 실패했거나 응답 형식이 어긋남"""


def _payload(result, call):
    """(0, ...) 형태의 성공 응답에서 값 부분만 꺼낸다."""
    if not isinstance(result, (tuple, list)) or len(result) < 2 or result[0] != 0:
        raise ReadError(f"{call} 실패: {result!r}")
    return list(result[1:])


def _finite(values, call):
    try:
        numbers = [float(v) for v in values]
    except (TypeError, ValueError) as error:
        raise ReadError(f"{call} 값 형식 오류: {values!r}") from error
    if not all(math.isfinite(v) for v in numbers):
        raise ReadError(f"{call} 값 형식 오류: {values!r}")
    return numbers


class JointReader:
    """관절 6개의 각도를 라디안으로 읽는다."""

    def __init__(self, robot):
        self._robot = robot

    def read(self):
        call = "GetActualJointPosDegree"
        degrees = _finite(_payload(self._robot.GetActualJointPosDegree(), call)[0], call)
        if len(degrees) != JOINT_COUNT:
            raise ReadError(f"{call} 관절 수 오류: {degrees!r}")
        return [math.radians(v) for v in degrees]


class GripperReader:
    """그리퍼 위치를 % 로 읽는다. 100 이 열림, 0 이 닫힘."""

    def __init__(self, robot):
        self._robot = robot

    def read(self):
        call = "GetGripperCurPosition"
        values = _payload(self._robot.GetGripperCurPosition(), call)
        # SDK 판에 따라 (0, [fault, pos]) 또는 (0, fault, pos) 로 온다.
        if len(values) == 1 and isinstance(values[0], (tuple, list)):
            values = list(values[0])
        if len(values) != 2:
            raise ReadError(f"{call} 응답 형식 오류: {values!r}")
        position = _finite(values[1:], call)[0]
        if not 0.0 <= position <= 100.0:
            raise ReadError(f"{call} 범위 밖: {position}")
        return position


# ── fr5_server 의 상태 발행에서 읽기 (기본, server_source.py) ──
# 2026-12-03: FR5 접속은 fr5_server 하나가 쥐므로 브리지는 서버가 흘려보내는 값을 받는다.

STALE_S = 0.5   # 이보다 오래된 값은 보내지 않는다 (서버가 끝났거나 접속을 빌려 감 → Unity 는 마지막 자세에 멈추고 끊김 경고)


def _fresh(source, stale_s, clock):
    sample, received = source.latest()
    if sample is None:
        raise ReadError("fr5_server 상태를 아직 받지 못함 (서버가 꺼져 있거나 다른 도구가 접속을 빌려 감)")
    age = clock() - received
    if age > stale_s:
        raise ReadError(f"fr5_server 상태가 {age:.1f} 초째 오지 않음 (서버가 끝났거나 다른 도구가 접속을 빌려 감)")
    return sample


class ServerJointReader:
    """관절 6개의 각도를 라디안으로 읽는다."""

    def __init__(self, source, stale_s=STALE_S, clock=None):
        import time
        self._source = source
        self._stale_s = stale_s
        self._clock = clock or time.monotonic

    def read(self):
        sample = _fresh(self._source, self._stale_s, self._clock)
        return [math.radians(v) for v in sample["joints_deg"]]


class ServerGripperReader:
    """그리퍼 위치를 % 로 읽는다. 100 이 열림, 0 이 닫힘 (실시간 상태의 gripper_position)."""

    def __init__(self, source, stale_s=STALE_S, clock=None):
        import time
        self._source = source
        self._stale_s = stale_s
        self._clock = clock or time.monotonic

    def read(self):
        position = _fresh(self._source, self._stale_s, self._clock)["gripper_pos"]
        if not 0.0 <= position <= 100.0:
            raise ReadError(f"gripper_position 범위 밖: {position}")
        return position
