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
