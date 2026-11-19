"""전달 추적 임계값.

계획안 4장 '전달 감지 규칙'의 값에서 출발했으나, 2026-11-19 측정 결과에 따라
판정 기준을 '손 모양'에서 '박스 유무'로 뒤집으면서 항목이 바뀌었다.
없어진 grip_hold_seconds 는 손이 박스를 쥔 모양이라고 분류기가 확신할 때까지
기다리던 시간이었다. 이제 쥔 모양을 신뢰하지 않으므로 기다릴 이유가 없다.

나중에 ROS 파라미터(launch 파일)로 옮길 값들이라 한곳에 모아 둔다.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class TransferConfig:
    # 키트박스 구역에 손이 이만큼 머물러야 '집으러 들어왔다'로 본다.
    # 지나가는 손을 거르기만 하면 되므로 예전 grip_hold_seconds(0.5)보다 짧다.
    reach_hold_seconds: float = 0.3
    # 손이 키트박스 구역을 나간 뒤 이 시간 안에 박스가 없어졌다고 읽히면 그 손이 집어 간 것으로 본다.
    # BoxPresence 가 손이 가리는 동안 판단을 멈추고, 바뀔 때 confirm_frames 만큼 확인하므로
    # 박스 유무는 손이 나간 뒤에야 따라온다. 그 지연을 받아 주는 창이다.
    pickup_window_seconds: float = 1.0
    # 집은 뒤 이 시간 안에 LIMO 적재 구역에 놓아야 한다
    transfer_timeout_seconds: float = 5.0
    # 적재 구역에 닿은 손이 빠지거나 비었을 때, 이만큼 이어지면 '놓았다'로 본다.
    # 이 판단은 전달을 성립시키는 쪽이라 짧아도 된다. 박스가 이미 키트박스 구역을
    # 떠난 것이 확인된 상태이므로 조금 일찍 확정해도 틀린 보고가 되지 않는다.
    release_grace_seconds: float = 0.2
    # 적재 구역에 닿기 전에 손이 사라졌을 때, 이만큼 안 돌아오면 취소로 본다.
    # 취소는 작업을 끊는 판단이라 길게 잡는다. 옆에서 보는 구도에서는 박스에 손이
    # 가려 검출이 끊기는 일이 흔하므로(s31·s33), 짧으면 멀쩡한 전달을 끊는다.
    lost_grace_seconds: float = 0.6

    def __post_init__(self):
        for name in ("reach_hold_seconds", "pickup_window_seconds", "transfer_timeout_seconds",
                     "release_grace_seconds", "lost_grace_seconds"):
            if getattr(self, name) < 0:
                raise ValueError("{} 는 0 이상이어야 합니다.".format(name))
        if self.transfer_timeout_seconds <= self.reach_hold_seconds:
            raise ValueError("transfer_timeout_seconds 가 reach_hold_seconds 보다 커야 합니다.")
