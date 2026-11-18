"""전달 추적 임계값. 모두 계획안 4장 '전달 감지 규칙'에서 나온 값이다.

나중에 ROS 파라미터(launch 파일)로 옮길 값들이라 한곳에 모아 둔다.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class TransferConfig:
    # 키트박스 구역에서 박스를 이만큼 쥐고 있어야 '집었다'로 본다
    grip_hold_seconds: float = 0.5
    # 집은 뒤 이 시간 안에 LIMO 적재 구역에 놓아야 한다
    transfer_timeout_seconds: float = 5.0
    # 손이 한두 프레임 끊겨도 바로 '놓았다'로 보지 않기 위한 여유
    release_grace_seconds: float = 0.2

    def __post_init__(self):
        for name in ("grip_hold_seconds", "transfer_timeout_seconds", "release_grace_seconds"):
            if getattr(self, name) < 0:
                raise ValueError("{} 는 0 이상이어야 합니다.".format(name))
        if self.transfer_timeout_seconds <= self.grip_hold_seconds:
            raise ValueError("transfer_timeout_seconds 가 grip_hold_seconds 보다 커야 합니다.")
