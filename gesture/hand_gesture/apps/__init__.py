"""실행 프로그램 본체. 루트의 collect_data.py 등은 옵션을 읽어 이 클래스를 부르기만 함.

    base      CameraApp: 카메라·창·q 종료·오류 알림 뼈대
    collect   CollectApp: 데이터 수집
    realtime  RealtimeApp: 실시간 확인
    train     Trainer: 교차 검증 + 학습 + 저장
"""
from .base import CameraApp
from .collect import CollectApp
from .realtime import RealtimeApp
from .train import Trainer

__all__ = ["CameraApp", "CollectApp", "RealtimeApp", "Trainer"]
