"""손동작 분류기 (랜덤 포레스트) 학습·저장·불러오기·예측."""
import os
from dataclasses import dataclass

import joblib
import numpy as np
import sklearn
from sklearn.ensemble import RandomForestClassifier

from .config import TrainConfig
from .errors import ModelLoadError, ModelMismatchError
from .features import HandShapeFeatures
from .labels import Gesture

@dataclass(frozen=True)
class Prediction:
    candidate: Gesture      # 확률이 가장 높은 라벨
    probability: float

    def accept(self, min_prob):
        """확률이 기준 미만이면 NONE."""
        return self.candidate if self.probability >= min_prob else Gesture.NONE


NO_HAND = Prediction(Gesture.NONE, 0.0)


class GestureClassifier:
    """특징값 추출기 + scikit-learn 분류기 한 쌍. 저장할 때 둘의 버전을 함께 기록."""

    def __init__(self, extractor=None, estimator=None, label_enum=Gesture):
        """label_enum: 라벨 문자열을 되돌릴 Enum. 기본은 구판 Gesture."""
        # `or`를 쓰면 안 됨: 학습 전 RandomForest는 bool 판정(len) 자체가 오류
        self.label_enum = label_enum
        self.extractor = HandShapeFeatures() if extractor is None else extractor
        self.estimator = RandomForestClassifier(n_jobs=-1, **TrainConfig().rf_params()) if estimator is None else estimator
        self.classes = []
        self.meta = {}

    @property
    def is_fitted(self):
        return bool(self.classes)

    def fit(self, X, y):
        """X: 특징값 (N, D), y: 라벨 문자열 (N,)."""
        if len(X) != len(y) or len(X) == 0:
            raise ValueError("특징값과 라벨 개수가 다르거나 비어 있습니다.")
        if len(set(y)) < 2:
            raise ValueError("라벨이 2종류 이상 있어야 학습할 수 있습니다.")
        self.estimator.fit(X, y)
        self.classes = [self.label_enum(c) for c in self.estimator.classes_]
        self._for_inference()
        return self

    def _for_inference(self):
        # 한 장씩 예측할 때 병렬 처리는 스레드 준비 시간이 더 걸려 오히려 느림 (수 ms → 수십 ms)
        if hasattr(self.estimator, "n_jobs"):
            self.estimator.set_params(n_jobs=1)

    def predict_features(self, X):
        return self.estimator.predict(X)

    def predict_proba_features(self, X):
        return self.estimator.predict_proba(X)

    def predict(self, hand):
        """Hand 하나 → Prediction. 손이 없으면 NO_HAND."""
        if hand is None:
            return NO_HAND
        if not self.is_fitted:
            raise RuntimeError("학습하지 않은 분류기입니다.")
        x = self.extractor(hand)
        if not np.isfinite(x).all():  # 랜드마크가 한 점에 겹치는 등 계산이 깨진 프레임은 판단 불가
            return NO_HAND
        proba = self.estimator.predict_proba(x.reshape(1, -1))[0]
        i = int(np.argmax(proba))
        return Prediction(self.classes[i], float(proba[i]))

    def save(self, path, **extra_meta):
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        meta = {"feature": self.extractor.signature, "sklearn_version": sklearn.__version__, **extra_meta}
        joblib.dump({"estimator": self.estimator, "classes": [c.value for c in self.classes], "meta": meta}, path)
        self.meta = meta

    @classmethod
    def load(cls, path, extractor=None, label_enum=Gesture):
        if not os.path.exists(path):
            raise ModelLoadError(f"{path} 가 없습니다. train_model.py를 먼저 실행하세요.")
        try:
            bundle = joblib.load(path)
            estimator, classes, meta = bundle["estimator"], bundle["classes"], bundle["meta"]
        except Exception as e:  # 깨진 파일, 다른 형식, scikit-learn 버전 차이로 못 읽는 경우
            raise ModelLoadError(f"{path} 를 읽을 수 없습니다 ({type(e).__name__}: {e}). 이 PC에서 다시 학습하세요.") from e
        obj = cls(extractor=extractor, estimator=estimator, label_enum=label_enum)
        obj.meta = meta
        if obj.meta["feature"] != obj.extractor.signature:
            raise ModelMismatchError(
                f"모델은 {obj.meta['feature']} 특징값으로 학습됐는데 현재는 {obj.extractor.signature}입니다. 다시 학습하세요.")
        try:
            obj.classes = [label_enum(c) for c in classes]
        except ValueError as e:
            raise ModelMismatchError(f"모델에 알 수 없는 라벨이 있습니다 ({e}). 다시 학습하세요.") from e
        obj._for_inference()
        return obj

    @property
    def version_warning(self):
        """학습 때와 scikit-learn 버전이 다르면 경고 문구, 같으면 None."""
        trained = self.meta.get("sklearn_version")
        if trained and trained != sklearn.__version__:
            return f"학습 scikit-learn {trained} ≠ 현재 {sklearn.__version__}. 이 PC에서 다시 학습하세요."
        return None
