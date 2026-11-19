"""회차(session) 단위 교차 검증과 하이퍼파라미터 탐색.

같은 회차의 연속 프레임은 거의 같아서, 프레임 단위로 나누면 시험 데이터를 미리 본 셈이 되어
정확도가 부풀려짐. 여기서는 시험 회차를 학습에 전혀 쓰지 않음.
"""
from dataclasses import dataclass, field

import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import classification_report, confusion_matrix
from sklearn.model_selection import GridSearchCV, StratifiedGroupKFold

from .config import TrainConfig
from .errors import DatasetError
from .labels import DANGEROUS_CONFUSIONS, label_values

@dataclass
class EvaluationReport:
    y_true: np.ndarray
    y_pred: np.ndarray
    n_splits: int
    labels: list = field(default_factory=list)
    # 라벨 집합마다 위험한 혼동이 다르다. 기본은 구판 손동작용
    dangerous_confusions: tuple = DANGEROUS_CONFUSIONS

    @property
    def accuracy(self):
        return float((self.y_true == self.y_pred).mean())

    @property
    def confusion(self):
        return confusion_matrix(self.y_true, self.y_pred, labels=self.labels)

    def dangerous(self):
        """[(정답, 예측, 횟수)] 중 0이 아닌 것."""
        cm, idx = self.confusion, {name: i for i, name in enumerate(self.labels)}
        out = []
        for t, p in self.dangerous_confusions:
            if t.value in idx and p.value in idx and (n := int(cm[idx[t.value], idx[p.value]])):
                out.append((t.value, p.value, n))
        return out

    def format(self):
        lines = [f"회차 단위 {self.n_splits}-fold 교차 검증 (정확도 {self.accuracy:.3f})",
                 classification_report(self.y_true, self.y_pred, labels=self.labels, digits=3, zero_division=0),
                 "혼동 행렬 (행 = 정답, 열 = 예측)"]
        width = max(len(name) for name in self.labels) + 2
        lines.append(" " * (width + 2) + "".join(f"{name:>{width}}" for name in self.labels))
        for label, row in zip(self.labels, self.confusion):
            lines.append(f"  {label:<{width}}" + "".join(f"{v:>{width}}" for v in row))
        bad = self.dangerous()
        if bad:
            lines += [f"[경고] {t}를 {p}로 {n}번 예측. 두 라벨 데이터를 더 모으세요." for t, p, n in bad]
        elif self.dangerous_confusions is DANGEROUS_CONFUSIONS:
            lines.append("위험한 혼동(주먹↔손 펴기, 주먹→엄지 척, 그 밖→엄지 척·OK 사인) 없음")
        elif self.dangerous_confusions:
            pairs = ", ".join(f"{t.value}→{p.value}" for t, p in self.dangerous_confusions)
            lines.append(f"위험한 혼동({pairs}) 없음")
        return "\n".join(lines)


class SessionCrossValidator:
    def __init__(self, extractor, config=None):
        self.extractor = extractor
        self.config = config or TrainConfig()
        self.n_splits = self.config.cv_splits
        self.seed = self.config.seed

    def splits(self, samples):
        stats = samples.stats()
        if len(samples) == 0:
            raise DatasetError("수집한 데이터가 없습니다. collect_data.py로 먼저 수집하세요.")
        if len(stats) < 2:
            raise DatasetError("라벨이 2종류 이상 있어야 학습할 수 있습니다.")
        min_sessions = min(s for _, s in stats.values())
        if min_sessions < 2:
            raise DatasetError("회차가 1번뿐인 라벨이 있어 회차 단위 검증을 할 수 없습니다. 더 수집하세요.")
        n = min(self.n_splits, min_sessions)
        cv = StratifiedGroupKFold(n_splits=n, shuffle=True, random_state=self.seed)
        return n, list(cv.split(samples.world, samples.labels, samples.sessions))

    def evaluate(self, samples, make_classifier, augmenter=None, labels=None, dangerous=None):
        """make_classifier(): 새 GestureClassifier. augmenter는 학습 fold에만 적용.

        labels: 보고서에 쓸 라벨 집합. None 이면 구판 Gesture (기존 동작).
        dangerous: 경고할 (정답, 예측) 쌍. None 이면 구판 목록, ()를 주면 검사하지 않음.
        """
        n, folds = self.splits(samples)
        X_all = self.extractor.transform(samples.world, samples.handedness)
        pred = np.empty(len(samples), dtype=object)
        for train_idx, test_idx in folds:
            X_train, y_train = X_all[train_idx], samples.labels[train_idx]
            if augmenter is not None:
                tr = samples.subset(train_idx)
                w, h, y_train, _ = augmenter(tr.world, tr.handedness, tr.labels, tr.sessions)
                X_train = self.extractor.transform(w, h)
            clf = make_classifier().fit(X_train, y_train)
            pred[test_idx] = clf.predict_features(X_all[test_idx])
        present = set(samples.labels)
        order = [v for v in label_values(labels) if v in present]
        confusions = DANGEROUS_CONFUSIONS if dangerous is None else tuple(dangerous)
        return EvaluationReport(samples.labels.astype(object), pred, n, order, confusions)

    def tune(self, samples, param_grid=None):
        """회차 단위 교차 검증으로 랜덤 포레스트 하이퍼파라미터 탐색. 가장 좋은 파라미터 dict 반환."""
        param_grid = param_grid or self.config.tune_grid
        n, folds = self.splits(samples)
        X = self.extractor.transform(samples.world, samples.handedness)
        base = RandomForestClassifier(n_jobs=-1, **{k: v for k, v in self.config.rf_params().items() if k not in param_grid})
        search = GridSearchCV(base, param_grid, cv=folds, scoring="f1_macro", n_jobs=1)
        search.fit(X, samples.labels)
        return search.best_params_, float(search.best_score_)
