"""2단계: 학습.

1. 회차 단위 교차 검증으로 실제에 가까운 정확도와 위험한 혼동을 확인
2. 전체 데이터로 다시 학습해 모델 파일로 저장
"""
import logging

from sklearn.ensemble import RandomForestClassifier

from ..classifier import GestureClassifier
from ..dataset import LandmarkDataset
from ..evaluation import SessionCrossValidator
from ..features import HandShapeFeatures, LandmarkAugmenter
from ..labels import Gesture

log = logging.getLogger("hand_gesture")


class Trainer:
    def __init__(self, config, tune=False):
        self.config = config
        self.extractor = HandShapeFeatures()
        self.validator = SessionCrossValidator(self.extractor, config.train)
        self.augmenter = LandmarkAugmenter.from_config(config.train) if config.train.augment_copies > 0 else None
        self.tune = tune
        self.params = config.train.rf_params()

    def make_classifier(self):
        return GestureClassifier(self.extractor, RandomForestClassifier(n_jobs=-1, **self.params))

    def run(self, csv_path, out_path):
        samples = LandmarkDataset(csv_path).load()
        self._print_stats(samples)

        if self.tune:
            print("\n하이퍼파라미터 탐색 중... (몇 분 걸립니다)")
            best, score = self.validator.tune(samples)
            self.params.update(best)
            print(f"최적 파라미터 {best} (f1_macro {score:.3f})")

        print()
        report = self.validator.evaluate(samples, self.make_classifier, self.augmenter)
        print(report.format())

        world, handedness, labels = samples.world, samples.handedness, samples.labels
        if self.augmenter is not None:
            world, handedness, labels, _ = self.augmenter(world, handedness, labels, samples.sessions)
        clf = self.make_classifier().fit(self.extractor.transform(world, handedness), labels)
        clf.save(out_path, cv_accuracy=report.accuracy, params=self.params, frames=len(samples))
        print(f"\n저장: {out_path} (특징값 {self.extractor.signature}, scikit-learn {clf.meta['sklearn_version']})")
        if report.dangerous():
            log.warning("위험한 혼동이 있는 상태로 저장했습니다. 데이터를 보강해 다시 학습하길 권합니다.")

    def _print_stats(self, samples):
        print("라벨별 데이터 (프레임 수 / 수집 회차 수)")
        stats, min_sessions = samples.stats(), self.config.collect.min_sessions
        for label, (frames, sessions) in stats.items():
            mark = "" if sessions >= min_sessions else f"  <- 회차 {min_sessions}번 이상 필요"
            print(f"  {label:<11} {frames:>5} / {sessions}{mark}")
        if missing := [g.value for g in Gesture.trainable() if g.value not in stats]:
            log.warning("수집하지 않은 라벨: %s (이 동작은 인식하지 못합니다)", ", ".join(missing))
