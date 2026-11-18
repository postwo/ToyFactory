"""전달 추적기에 넣는 입력.

추적기는 MediaPipe 도 카메라도 직접 쓰지 않는다. 아래 값만 받으므로
합성 데이터로 전체 규칙을 시험할 수 있다.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class HandObservation:
    """한 프레임에서 본 손 하나."""

    x: float           # 화면 비율 0~1
    y: float
    holding: bool      # 박스를 쥔 손으로 확정됐는가 (10프레임 중 7 + 확률 0.7)
    size: float = 1.0  # 손 크기. 손이 둘일 때 큰 쪽을 고르는 데 쓴다

    def __post_init__(self):
        for v in (self.x, self.y):
            if not 0.0 <= v <= 1.0:
                raise ValueError("손 좌표는 0~1 비율이어야 합니다 ({}).".format(v))
        if self.size <= 0:
            raise ValueError("size 는 0보다 커야 합니다.")


@dataclass(frozen=True)
class SceneObservation:
    """손 말고 화면에서 보는 것.

    box_in_kit_zone 은 키트박스 구역의 영상 차이로 구한다. 손 모양만으로는
    빈손과 박스 든 손을 가르기 어려워서, 계획안이 이 둘을 함께 보라고 정해 두었다.
    """

    box_in_kit_zone: bool = True


def largest(hands):
    """손이 둘 이상이면 가장 크게 보이는 하나만 쓴다 (계획안 9장)."""
    return max(hands, key=lambda h: h.size) if hands else None
