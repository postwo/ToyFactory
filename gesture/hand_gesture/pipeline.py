"""프레임 → 명령까지의 전체 인식 과정.

ROS 손동작 노드는 이 클래스만 쓰면 됨: 프레임을 넣고, 결과의 command가 None이 아니면 /hand_action 발행.
검출기·분류기를 생성자로 받으므로 웹캠 없이 가짜 검출기로 테스트할 수 있음.

예외 처리: 한 프레임의 검출·분류 오류는 '손 없음'으로 처리하고 계속 진행 (노드가 죽으면 정지 명령도
못 받으므로). 같은 오류가 max_consecutive_errors번 연속되면 그때 예외를 올려 노드 재시작에 맡김.
"""
import logging
from dataclasses import dataclass

from .classifier import NO_HAND, GestureClassifier, Prediction
from .config import ConfirmConfig, GestureConfig, RuntimeConfig
from .confirm import HoldGate, MajorityVoteConfirmer
from .detector import HandDetector, largest_hand
from .errors import GestureError
from .filters import HandSmoother
from .labels import Command, Direction, Gesture

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class RecognitionResult:
    hand: object                # Hand 또는 None
    prediction: Prediction      # 이 프레임의 분류 결과 (기준 적용 전)
    raw: Gesture                # 기준(min_prob) 적용 후. 손이 없거나 확률이 낮으면 NONE
    confirmed: Gesture          # 다수결로 확정된 값
    confidence: float           # 확정에 참여한 프레임들의 평균 확률
    command: object = None      # 확정값이 바뀐 순간(OK 사인처럼 유지 시간이 있는 라벨은 그만큼 유지한 순간)에만 Command, 그 외 None
    latency: object = None      # 명령이 나온 순간, 손이 처음 보인 뒤 걸린 시간(초)
    error: object = None        # 이 프레임에서 난 오류 (있으면 hand는 None으로 처리됨)
    # 확정값이 POINT_SIDE인 동안 매 프레임의 가리키는 방향, 그 외 NONE. command는 확정값이 바뀔 때만 나오므로
    # 같은 라벨 안에서 왼쪽↔오른쪽이 바뀌는 것은 이 값으로 알아야 함
    direction: Direction = Direction.NONE


class RecognitionError(GestureError):
    """검출·분류 오류가 계속 이어짐."""


class GestureRecognizer:
    def __init__(self, detector, classifier, confirm=None, smoother=None, selector=largest_hand,
                 runtime=None):
        self.detector = detector
        self.classifier = classifier
        self.confirm_config = confirm or ConfirmConfig()
        self.confirmer = MajorityVoteConfirmer(self.confirm_config)
        self.hold_gate = HoldGate(self.confirm_config.hold_seconds)
        self.smoother = smoother or HandSmoother()
        self.selector = selector
        runtime = runtime or RuntimeConfig()
        self.max_consecutive_errors = runtime.max_consecutive_errors
        self.pointing_deadband = runtime.pointing_deadband
        self._hand_since = None
        self._errors = 0

    @classmethod
    def from_config(cls, config=None):
        config = config or GestureConfig()
        classifier = GestureClassifier.load(config.paths.classifier_model)  # 먼저 불러서 실패하면 검출기를 안 만듦
        return cls(
            detector=HandDetector(config.detector),
            classifier=classifier,
            confirm=config.confirm,
            runtime=config.runtime,
            smoother=HandSmoother(config.smoothing),
        )

    def _recognize(self, image, timestamp):
        hand = self.smoother(self.selector(self.detector.detect(image, timestamp)), timestamp)
        return hand, self.classifier.predict(hand)

    def process(self, image, timestamp):
        error = None
        try:
            hand, prediction = self._recognize(image, timestamp)
            self._errors = 0
        except Exception as e:  # 한 프레임 오류로 노드가 죽지 않게 함
            self._errors += 1
            if self._errors == 1:
                log.warning("인식 오류 (손 없음으로 처리): %s: %s", type(e).__name__, e)
            if self._errors >= self.max_consecutive_errors:
                raise RecognitionError(f"인식 오류가 {self._errors}번 연속 발생했습니다: {e}") from e
            self.smoother.reset()
            hand, prediction, error = None, NO_HAND, e

        if hand is None:
            self._hand_since = None
        elif self._hand_since is None:
            self._hand_since = timestamp
        raw = prediction.accept(self.confirm_config.min_prob)

        self.confirmer.update(raw, prediction.probability)
        emitted = self.hold_gate.update(self.confirmer.confirmed, timestamp)
        direction = Direction.NONE
        if hand is not None and self.confirmer.confirmed is Gesture.POINT_SIDE:
            direction = hand.pointing_side(self.pointing_deadband)
        command = latency = None
        if emitted is not None:
            command = Command.from_gesture(emitted, direction)
            if self._hand_since is not None and emitted is not Gesture.NONE:
                latency = timestamp - self._hand_since
        return RecognitionResult(hand, prediction, raw, self.confirmer.confirmed,
                                 self.confirmer.confidence, command, latency, error, direction)

    def reset(self):
        self.confirmer.reset()
        self.hold_gate.reset()
        self.smoother.reset()
        self._hand_since = None
        self._errors = 0

    def close(self):
        if hasattr(self.detector, "close"):
            self.detector.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
