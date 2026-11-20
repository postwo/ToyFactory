"""키트박스 적재(전달) 감지.

MediaPipe 가 내는 손 정보를 받아 `/kit_event` 로 나갈 판단을 한다.
개정안에서 MediaPipe 는 적재 감지에만 쓴다. 정지·재개는 비상정지·재개 버튼이 맡는다.

    zones         웹캠 화면 구역 (Zones, Zone)
    box_presence  박스 유무를 영상 차이로 판단 (BoxPresence — 키트박스 구역, LIMO 적재함)
    observations  추적기 입력 (HandObservation, SceneObservation)
    tracker       전달 추적 상태 머신 (TransferTracker)
    release       손 놓기 판정, 화각을 LIMO 위로 좁힌 판 (ReleaseTracker)
    events        결과 (KitEvent, KitEventType, CancelReason)
    config        임계값 (TransferConfig)
"""
from .box_presence import WHOLE_FRAME, BoxPresence, BoxPresenceConfig, zone_patch
from .config import TransferConfig
from .events import CancelReason, KitEvent, KitEventType
from .observations import HandObservation, SceneObservation, largest
from .release import ReleaseConfig, ReleaseState, ReleaseTracker, Verdict, finger_curl, judge
from .tracker import TransferState, TransferTracker
from .zones import KIT_BOX, LIMO_LOAD, Zone, ZoneError, Zones

__all__ = [
    "BoxPresence", "BoxPresenceConfig", "WHOLE_FRAME", "zone_patch",
    "TransferConfig", "CancelReason", "KitEvent", "KitEventType",
    "HandObservation", "SceneObservation", "largest",
    "TransferState", "TransferTracker",
    "ReleaseConfig", "ReleaseState", "ReleaseTracker", "Verdict", "finger_curl", "judge",
    "KIT_BOX", "LIMO_LOAD", "Zone", "ZoneError", "Zones",
]
