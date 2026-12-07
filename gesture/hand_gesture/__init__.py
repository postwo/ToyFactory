"""손동작 인식 패키지. ROS 노드와 실행 스크립트가 함께 씀.

    camera      웹캠 입력 (Camera, ThreadedCamera, FpsMeter)
    detector    MediaPipe 손 검출 (HandDetector, Hand)
    filters     랜드마크 떨림 제거 (OneEuroFilter, HandSmoother)
    features    특징값 (HandShapeFeatures, LandmarkAugmenter)
    classifier  분류기 (GestureClassifier, Prediction)
    confirm     다수결 확정 (MajorityVoteConfirmer)
    pipeline    전체 인식 과정 (GestureRecognizer)
    dataset     수집 CSV (LandmarkDataset)
    collection  수집 진행 상태 (SampleCollector)
    evaluation  회차 단위 교차 검증 (SessionCrossValidator)
    visualize   화면 표시 (Overlay, Window)
"""
from .classifier import GestureClassifier, Prediction
from .config import CameraConfig, ConfirmConfig, DetectorConfig, GestureConfig, Paths, SmoothingConfig
from .labels import Action, Command, Gesture
from .pipeline import GestureRecognizer, RecognitionResult

__all__ = [
    "Action", "CameraConfig", "Command", "ConfirmConfig", "DetectorConfig", "Gesture", "GestureClassifier",
    "GestureConfig", "GestureRecognizer", "Paths", "Prediction", "RecognitionResult", "SmoothingConfig",
]
