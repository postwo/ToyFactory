"""설정값. 나중에 ROS 파라미터(launch 파일)로 옮길 값들을 한 곳에 모음.

코드에는 튜닝할 숫자를 직접 쓰지 않고 이 파일의 기본값만 씀. 기본값은 환경변수로 덮어쓸 수 있음:

    GESTURE_<구역>_<항목>=값        예) GESTURE_CONFIRM_MIN_PROB=0.8
                                        GESTURE_CAMERA_DEVICE=/dev/video2
                                        GESTURE_PATHS_DATASET_CSV=/data/gestures.csv
    GESTURE_CONFIRM_HOLD_SECONDS_<라벨>=초   예) GESTURE_CONFIRM_HOLD_SECONDS_OK_SIGN=3

GestureConfig.from_env()가 읽음. 실행 스크립트의 옵션(--camera 등)은 환경변수보다 우선함.
"""
import os
from dataclasses import dataclass, field, fields, is_dataclass, replace

from .errors import ConfigError
from .labels import Gesture

ENV_PREFIX = "GESTURE_"


def _check(ok, message):
    if not ok:
        raise ConfigError(message)


ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _device(raw):
    """'0' → 0, '/dev/video2' → 그대로."""
    return int(raw) if raw.isdigit() else raw


def _optional_int(raw):
    return None if raw.lower() in ("", "none") else int(raw)


@dataclass
class Paths:
    landmarker_model: str = os.path.join(ROOT_DIR, "models", "hand_landmarker.task")
    classifier_model: str = os.path.join(ROOT_DIR, "models", "gesture_rf.joblib")
    dataset_csv: str = os.path.join(ROOT_DIR, "data", "gestures.csv")


@dataclass
class CameraConfig:
    device: object = field(default=0, metadata={"env": _device})   # 번호(0) 또는 경로(/dev/v4l/by-id/...)
    width: int = 640
    height: int = 480
    fps: int = 30
    fourcc: str = "MJPG"
    # 수집과 실시간에서 반드시 같아야 함. 바꾸면 MediaPipe의 왼손/오른손 판정이 뒤바뀜
    flip: bool = True
    # 별도 스레드가 계속 읽어 항상 최신 프레임만 처리 (카메라 버퍼에 밀린 옛 프레임 때문에 생기는 지연 제거)
    threaded: bool = True
    open_retries: int = 3               # 시작할 때 열기 재시도 횟수 (계획안: 3번 연속 실패하면 멈춤)
    reconnect_interval: float = 1.0     # 사용 중 끊기면 이 간격(초)으로 재연결 시도
    max_reconnects: object = field(default=None, metadata={"env": _optional_int})   # None이면 무한 재시도
    # 화면 일부만 잘라 씀 (화면 비율 0~1, flip 뒤 기준). 적재 감지는 LIMO 위만 남김.
    # 잘라 낸 부분만 MediaPipe에 들어가므로 손이 크게 잡힘. 줌으로 맞출 수 있으면 줌이 화질상 낫다
    crop_x0: float = 0.0
    crop_y0: float = 0.0
    crop_x1: float = 1.0
    crop_y1: float = 1.0

    def __post_init__(self):
        _check(self.width > 0 and self.height > 0 and self.fps > 0, "해상도와 fps는 양수여야 합니다.")
        _check(len(self.fourcc) == 4, "fourcc는 4글자여야 합니다 (예: MJPG).")
        _check(self.open_retries >= 1 and self.reconnect_interval > 0, "재시도 설정이 잘못됐습니다.")
        _check(0.0 <= self.crop_x0 < self.crop_x1 <= 1.0 and 0.0 <= self.crop_y0 < self.crop_y1 <= 1.0,
               "crop은 0 <= x0 < x1 <= 1, 0 <= y0 < y1 <= 1 이어야 합니다.")

    @property
    def crop(self):
        """(x0, y0, x1, y1). 자르지 않으면 None."""
        box = (self.crop_x0, self.crop_y0, self.crop_x1, self.crop_y1)
        return None if box == (0.0, 0.0, 1.0, 1.0) else box


@dataclass
class DetectorConfig:
    model_path: str = field(default_factory=lambda: Paths().landmarker_model)
    num_hands: int = 2          # 2개까지 찾고 가장 크게 보이는 손 하나만 씀
    min_detection_confidence: float = 0.5
    min_presence_confidence: float = 0.5
    min_tracking_confidence: float = 0.5
    # MediaPipe는 화면 속 손 모양 기준으로 판정해서, 좌우 반전(flip)한 화면에서는 실제 손과 반대로 나옴.
    # True면 바꿔서 실제 손 기준으로 맞춤. 데이터를 모은 뒤에 바꾸면 학습 데이터와 어긋나므로 다시 수집해야 함
    swap_handedness: bool = True

    def __post_init__(self):
        _check(self.num_hands >= 1, "num_hands는 1 이상이어야 합니다.")
        for v in (self.min_detection_confidence, self.min_presence_confidence, self.min_tracking_confidence):
            _check(0.0 <= v <= 1.0, "신뢰도 기준은 0~1이어야 합니다.")


@dataclass
class SmoothingConfig:
    """One Euro 필터. 느리게 움직일 때는 떨림을 많이 거르고, 빠르게 움직일 때는 지연을 줄임."""

    enabled: bool = True
    min_cutoff: float = 1.5     # 낮을수록 정지 상태 떨림을 더 거름 (Hz)
    beta_world: float = 30.0    # 클수록 빠른 움직임에 빨리 따라감 (world 좌표, m 단위)
    beta_image: float = 5.0     # 화면 좌표(0~1) 단위
    d_cutoff: float = 1.0
    max_gap: float = 0.3        # 프레임 간격이 이보다 길면 (처리 지연, 재연결) 필터를 초기화

    def __post_init__(self):
        _check(self.min_cutoff > 0 and self.d_cutoff > 0, "cutoff는 양수여야 합니다.")
        _check(self.beta_world >= 0 and self.beta_image >= 0, "beta는 0 이상이어야 합니다.")


@dataclass
class ConfirmConfig:
    window: int = 10            # 다수결에 쓰는 최근 프레임 수
    min_votes: int = 7          # 확정에 필요한 같은 결과 수
    min_prob: float = 0.7       # 이보다 낮은 확률은 NONE
    # 확정된 뒤 이만큼(초) 유지해야 명령을 내는 라벨. 여기에 없는 라벨은 확정 즉시 명령
    hold_seconds: dict = field(default_factory=lambda: {Gesture.OK_SIGN.value: 2.0})

    def __post_init__(self):
        known = {g.value for g in Gesture.trainable()}
        for label, seconds in self.hold_seconds.items():
            _check(label in known, f"hold_seconds에 알 수 없는 라벨이 있습니다: {label}")
            _check(seconds >= 0, f"hold_seconds[{label}]는 0 이상이어야 합니다.")
        _check(self.window >= 1, "window는 1 이상이어야 합니다.")
        _check(1 <= self.min_votes <= self.window, f"min_votes는 1~window({self.window})여야 합니다.")
        _check(0.0 <= self.min_prob <= 1.0, "min_prob는 0~1이어야 합니다.")


@dataclass
class CollectConfig:
    count: int = 100            # 한 회차에 저장할 프레임 수
    delay: float = 2.0          # 키를 누른 뒤 녹화 시작까지 대기(초)
    min_sessions: int = 3       # 라벨마다 필요한 최소 수집 회차 수 (회차 단위 검증이 이 단위로 나눔)

    def __post_init__(self):
        _check(self.count >= 1, "count는 1 이상이어야 합니다.")
        _check(self.delay >= 0, "delay는 0 이상이어야 합니다.")
        _check(self.min_sessions >= 1, "min_sessions는 1 이상이어야 합니다.")


@dataclass
class TrainConfig:
    augment_copies: int = 2         # 잡음 증강 복사본 수 (0이면 끔)
    augment_noise_m: float = 0.003  # MediaPipe 떨림을 흉내 내는 잡음 크기(m)
    cv_splits: int = 5              # 회차 단위 교차 검증 fold 수 (회차가 적은 라벨에 맞춰 자동으로 줄어듦)
    seed: int = 0
    n_estimators: int = 150         # 랜덤 포레스트 트리 수
    min_samples_leaf: int = 1
    class_weight: str = "balanced"
    # --tune이 탐색하는 값. 환경변수로는 바꾸지 않음
    tune_grid: dict = field(default_factory=lambda: {
        "n_estimators": [100, 200, 300],
        "max_depth": [None, 12, 20],
        "min_samples_leaf": [1, 2, 4],
        "max_features": ["sqrt", 0.3],
    }, metadata={"env": False})

    def __post_init__(self):
        _check(self.augment_copies >= 0 and self.augment_noise_m >= 0, "증강 설정은 0 이상이어야 합니다.")
        _check(self.cv_splits >= 2, "cv_splits는 2 이상이어야 합니다.")
        _check(self.n_estimators >= 1 and self.min_samples_leaf >= 1, "랜덤 포레스트 설정이 잘못됐습니다.")

    def rf_params(self):
        """RandomForestClassifier 인자 (n_jobs 제외)."""
        return dict(n_estimators=self.n_estimators, min_samples_leaf=self.min_samples_leaf,
                    class_weight=self.class_weight, random_state=self.seed)


@dataclass
class RuntimeConfig:
    max_consecutive_errors: int = 30    # 이만큼 연속으로 오류가 나면 예외를 올려 노드 재시작에 맡김
    min_fps: float = 15.0               # 이보다 느리면 화면에 빨간색으로 표시
    pointing_deadband: float = 0.3      # 검지 방향의 좌우 성분이 이보다 작으면 방향 없음 (0~1)

    def __post_init__(self):
        _check(self.max_consecutive_errors >= 1 and self.min_fps > 0, "runtime 설정이 잘못됐습니다.")
        _check(0.0 <= self.pointing_deadband <= 1.0, "pointing_deadband는 0~1이어야 합니다.")


def _cast(raw, current, name, parse=None):
    """환경변수 문자열 → 현재 값과 같은 타입."""
    try:
        if parse is not None:
            return parse(raw)
        if isinstance(current, bool):
            if raw.lower() in ("1", "true", "yes", "on"):
                return True
            if raw.lower() in ("0", "false", "no", "off"):
                return False
            raise ValueError(raw)
        if isinstance(current, (int, float)):
            return type(current)(raw)
    except ValueError:
        raise ConfigError(f"환경변수 {name}={raw!r} 를 읽을 수 없습니다.") from None
    return raw


def _with_env(section, prefix, environ):
    """dataclass 설정의 각 항목을 GESTURE_... 환경변수로 덮어쓴 새 설정."""
    changes = {}
    for f in fields(section):
        if f.metadata.get("env") is False:
            continue
        name, value = prefix + f.name.upper(), getattr(section, f.name)
        if is_dataclass(value):
            changes[f.name] = _with_env(value, name + "_", environ)
        elif isinstance(value, dict):   # {라벨: 초} 형태. GESTURE_..._<라벨>
            merged = dict(value)
            for key, raw in environ.items():
                if key.startswith(name + "_"):
                    merged[key[len(name) + 1:]] = _cast(raw, 0.0, key)
            changes[f.name] = merged
        elif name in environ:
            changes[f.name] = _cast(environ[name], value, name, f.metadata.get("env"))
    return replace(section, **changes)   # 값 검사(__post_init__)를 다시 거침


@dataclass
class GestureConfig:
    paths: Paths = field(default_factory=Paths)
    camera: CameraConfig = field(default_factory=CameraConfig)
    detector: DetectorConfig = field(default_factory=DetectorConfig)
    smoothing: SmoothingConfig = field(default_factory=SmoothingConfig)
    confirm: ConfirmConfig = field(default_factory=ConfirmConfig)
    collect: CollectConfig = field(default_factory=CollectConfig)
    train: TrainConfig = field(default_factory=TrainConfig)
    runtime: RuntimeConfig = field(default_factory=RuntimeConfig)

    @classmethod
    def from_env(cls, environ=None):
        """기본값에 GESTURE_<구역>_<항목> 환경변수를 덮어쓴 설정."""
        environ = os.environ if environ is None else environ
        config = _with_env(cls(), ENV_PREFIX, environ)
        if ENV_PREFIX + "DETECTOR_MODEL_PATH" not in environ:   # 검출기 모델은 paths를 따라감
            config = replace(config, detector=replace(config.detector, model_path=config.paths.landmarker_model))
        return config
