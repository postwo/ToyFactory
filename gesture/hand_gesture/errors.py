"""패키지 예외. 실행 스크립트와 ROS 노드는 GestureError 하나만 잡아도 됨."""


class GestureError(Exception):
    """이 패키지에서 나는 모든 예외의 부모."""


class ConfigError(GestureError, ValueError):
    """설정값이 잘못됨."""


class CameraError(GestureError):
    """카메라를 열 수 없음 (재시도 후에도 실패)."""


class ModelLoadError(GestureError):
    """모델 파일이 없거나 깨졌음."""


class ModelMismatchError(ModelLoadError):
    """다른 특징값 방식으로 학습한 모델."""


class DatasetError(GestureError):
    """수집 데이터가 없거나 형식이 다르거나 학습하기에 부족함."""
