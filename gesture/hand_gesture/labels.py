"""손동작 라벨과 상태 머신 명령.

라벨마다 수집 키와 명령을 한 표(_SPECS)에 모아 둠. 유지 시간 같은 튜닝값은 config.py에 있음.
라벨을 추가하거나 바꿀 때는 Gesture와 _SPECS만 고치면 수집·학습·실시간이 함께 따라옴.
"""
from dataclasses import dataclass
from enum import Enum, IntEnum


class Action(IntEnum):
    """상태 머신에 보내는 동작 종류. HandAction.msg가 확정되면 그 값에 맞출 것."""

    NONE = 0
    START = 1           # 자동 반복 시작·재출발, 하역 완료
    STOP = 2            # 두 모드 공통 정지, 하역 시작
    MODE_SWITCH = 3     # 자동 ↔ 수동 모드 전환
    FORWARD = 4         # 수동 전진
    TURN = 5            # 수동 좌·우회전
    SPIN = 6            # 수동 제자리 회전


class Direction(IntEnum):
    """TURN 명령의 방향. 화면 기준(좌우 반전한 화면이므로 사용자 기준과 같음)."""

    LEFT = -1
    NONE = 0
    RIGHT = 1


@dataclass(frozen=True)
class GestureSpec:
    key: str                    # 수집 프로그램에서 누르는 키 (NONE은 빈 문자열)
    description: str            # 화면·문서에 보여 줄 손 모양 설명
    action: Action = Action.NONE


class Gesture(str, Enum):
    """분류기가 내는 손동작. NONE은 학습 라벨이 아니라 '손 없음/판단 불가'를 뜻함."""

    OPEN = "OPEN"
    CLOSED = "CLOSED"
    OK_SIGN = "OK_SIGN"
    THUMB_UP = "THUMB_UP"
    POINT_SIDE = "POINT_SIDE"
    SHAKA = "SHAKA"
    OTHER = "OTHER"
    NONE = "NONE"

    @classmethod
    def trainable(cls):
        return [g for g in cls if g is not cls.NONE]

    @classmethod
    def from_key(cls, key):
        """수집 키 → Gesture. 모르는 키면 None."""
        return next((g for g in cls.trainable() if g.spec.key == key), None)

    @classmethod
    def key_legend(cls):
        """화면과 안내문에 쓰는 '키=라벨' 목록."""
        return "  ".join(f"{g.spec.key} {g.value}" for g in cls.trainable()) + "  q quit"

    @property
    def spec(self):
        return _SPECS[self]

    def __str__(self):
        return self.value


_SPECS = {
    Gesture.OPEN: GestureSpec("o", "손 펴기", Action.START),
    Gesture.CLOSED: GestureSpec("f", "주먹", Action.STOP),
    Gesture.OK_SIGN: GestureSpec("k", "OK 사인", Action.MODE_SWITCH),
    Gesture.THUMB_UP: GestureSpec("t", "엄지 척", Action.FORWARD),
    Gesture.POINT_SIDE: GestureSpec("p", "검지로 옆 가리키기 (좌·우 모두)", Action.TURN),
    Gesture.SHAKA: GestureSpec("s", "샤카 (엄지와 새끼만 펴기)", Action.SPIN),
    Gesture.OTHER: GestureSpec("x", "그 밖의 손 모양"),
    Gesture.NONE: GestureSpec("", "손 없음·판단 불가"),
}


def label_values(labels=None):
    """라벨 집합 → 학습에 쓰는 문자열 목록.

    labels 는 Enum 클래스(trainable()이 있으면 그것을 씀)나 멤버 목록. None 이면 구판 Gesture.
    적재 감지처럼 다른 라벨 집합으로 같은 학습 부품을 쓰기 위해 둔다.
    """
    if labels is None:
        labels = Gesture
    members = labels.trainable() if hasattr(labels, "trainable") else list(labels)
    return [getattr(m, "value", m) for m in members]


# (정답, 예측) 중 하나라도 있으면 안 되는 혼동. 학습 결과 보고서가 경고함
DANGEROUS_CONFUSIONS = (
    (Gesture.CLOSED, Gesture.OPEN),         # 정지하려다 출발
    (Gesture.OPEN, Gesture.CLOSED),
    (Gesture.CLOSED, Gesture.THUMB_UP),     # 정지하려다 전진
    (Gesture.OTHER, Gesture.THUMB_UP),      # 명령이 아닌 손 모양에 전진
    (Gesture.OTHER, Gesture.OK_SIGN),       # 명령이 아닌 손 모양에 모드 전환
    (Gesture.OPEN, Gesture.OK_SIGN),
)


@dataclass(frozen=True)
class Command:
    """상태 머신에 보낼 명령."""

    action: Action
    direction: Direction = Direction.NONE   # TURN일 때만 LEFT/RIGHT

    @classmethod
    def from_gesture(cls, gesture, direction=Direction.NONE):
        action = gesture.spec.action
        return cls(action, direction if action is Action.TURN else Direction.NONE)

    def __str__(self):
        return f"{self.action.name} {self.direction.name}" if self.direction is not Direction.NONE else self.action.name
