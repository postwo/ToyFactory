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
    # 분류기가 '박스 든 손'이라고 본 결과 (10프레임 중 7 + 확률 0.7).
    # 참고용이다. 추적기는 이 값이 True 인 것은 믿지 않고, False 인 것만 쓴다.
    # 2026-11-19 측정: 촬영 묶음에 따라 박스 든 손 recall 이 0.08~0.98 로 흔들렸지만
    # 빈손 recall 은 0.89~0.97 로 안정적이었다. 즉 "비었다"는 말은 믿을 만하고
    # "쥐었다"는 말은 믿을 수 없다. 집었는지는 박스 유무로 따로 판단한다.
    holding: bool = False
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

    box_in_kit_zone 은 키트박스 구역의 영상 차이로 구한다 (BoxPresence).
    전달이 성립했는지는 이 값이 정한다. 손 모양이 아니라 박스가 실제로
    키트박스 구역을 떠났는지가 '집었다'의 근거다.

    기본값이 True 인 것은 안전한 쪽이기 때문이다. 박스가 있다고 보면
    집었다고 확정할 수 없고, 따라서 빈 LIMO 를 출발시킬 수 없다.

    box_on_limo_deck 은 화각을 LIMO 적재함 위로 좁힌 판에서 쓴다 (BoxPresence.limo_deck).
    빈 적재함을 기준으로 찍어 박스가 생겼는지를 본다. 손 움직임이 '놓았다'고 해도
    적재함에 박스가 안 보이면 전달이 성립하지 않는다 (M1: 빈손 오인 0회).

    None 은 **정보 없음**이고, 그때 추적기는 이 근거를 아예 쓰지 않는다. False 와 다르다.
    박스 유무를 연결하지 않고 손 움직임만으로 돌리는 경우가 있어 둘을 가른다.
    """

    box_in_kit_zone: bool = True
    box_on_limo_deck: object = None     # True=있음, False=없음, None=정보 없음


def largest(hands):
    """손이 둘 이상이면 가장 크게 보이는 하나만 쓴다 (계획안 9장)."""
    return max(hands, key=lambda h: h.size) if hands else None
