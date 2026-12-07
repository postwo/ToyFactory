"""3단계: 박스 든 손 / 빈손 분류기 학습.

hand_gesture 의 학습 부품(HandShapeFeatures, SessionCrossValidator, LandmarkAugmenter)을
그대로 쓰고 라벨 집합만 KitHandLabel 로 바꾼다. 구판 7개 라벨 코드는 건드리지 않는다.

    1. 회차 단위 교차 검증으로 실제에 가까운 정확도와 위험한 혼동을 확인
    2. 전체 데이터로 다시 학습해 models/kit_rf.joblib 에 저장
"""
import logging
import os

from sklearn.ensemble import RandomForestClassifier

from hand_gesture.classifier import GestureClassifier
from hand_gesture.config import ROOT_DIR
from hand_gesture.dataset import LandmarkDataset
from hand_gesture.evaluation import SessionCrossValidator
from hand_gesture.features import HandShapeFeatures, LandmarkAugmenter

from .collect import DATASET_CSV, KitHandLabel

log = logging.getLogger("hand_gesture")

MODEL_PATH = os.path.join(ROOT_DIR, "models", "kit_rf.joblib")

# 빈손을 박스 든 손으로 잘못 보면 빈 LIMO 가 출발한다. 계획안 M1 이 이 오인만 0회를 요구한다.
# 반대 방향(박스 든 손 → 빈손)은 다시 올리면 되므로 경고하지 않는다.
DANGEROUS_CONFUSIONS = ((KitHandLabel.EMPTY_HAND, KitHandLabel.HOLDING_BOX),)


class KitTrainer:
    """hand_gesture 의 Trainer 와 같은 흐름. 라벨 집합만 KitHandLabel 이다."""

    def __init__(self, config, tune=False):
        self.config = config
        self.extractor = HandShapeFeatures()
        self.validator = SessionCrossValidator(self.extractor, config.train)
        self.augmenter = LandmarkAugmenter.from_config(config.train) if config.train.augment_copies > 0 else None
        self.tune = tune
        self.params = config.train.rf_params()

    def make_classifier(self):
        return GestureClassifier(self.extractor,
                                 RandomForestClassifier(n_jobs=-1, **self.params),
                                 label_enum=KitHandLabel)

    def run(self, csv_path=None, out_path=None):
        csv_path = csv_path or DATASET_CSV
        out_path = out_path or MODEL_PATH
        samples = LandmarkDataset(csv_path, labels=KitHandLabel).load()
        self._print_stats(samples)

        if self.tune:
            print("\n하이퍼파라미터 탐색 중... (몇 분 걸립니다)")
            best, score = self.validator.tune(samples)
            self.params.update(best)
            print(f"최적 파라미터 {best} (f1_macro {score:.3f})")

        print()
        report = self.validator.evaluate(samples, self.make_classifier, self.augmenter,
                                         labels=KitHandLabel, dangerous=DANGEROUS_CONFUSIONS)
        print(report.format())

        world, handedness, labels = samples.world, samples.handedness, samples.labels
        if self.augmenter is not None:
            world, handedness, labels, _ = self.augmenter(world, handedness, labels, samples.sessions)
        clf = self.make_classifier().fit(self.extractor.transform(world, handedness), labels)
        clf.save(out_path, cv_accuracy=report.accuracy, params=self.params, frames=len(samples))
        print(f"\n저장: {out_path} (특징값 {self.extractor.signature}, scikit-learn {clf.meta['sklearn_version']})")
        if report.dangerous():
            log.warning("빈손을 박스 든 손으로 본 경우가 있습니다. 빈 LIMO 가 출발할 수 있으니 데이터를 보강하세요.")
        return report

    def _print_stats(self, samples):
        print("라벨별 데이터 (프레임 수 / 수집 회차 수)")
        stats, min_sessions = samples.stats(), self.config.collect.min_sessions
        for label, (frames, sessions) in stats.items():
            mark = "" if sessions >= min_sessions else f"  <- 회차 {min_sessions}번 이상 필요"
            print(f"  {label:<12} {frames:>5} / {sessions}{mark}")
        if missing := [g.value for g in KitHandLabel if g.value not in stats]:
            log.warning("수집하지 않은 라벨: %s (이 상태는 구분하지 못합니다)", ", ".join(missing))
