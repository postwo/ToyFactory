"""적재 감지 분류기 학습 (kit_transfer/train.py).

구판 7라벨 코드를 건드리지 않고 같은 학습 부품을 두 라벨로 쓰는지 확인한다.
합성 손을 쓰므로 카메라도 수집 데이터도 필요 없다.
"""
import csv
import importlib.util
import os
from dataclasses import replace

import numpy as np
import pytest

from hand_gesture import GestureConfig
from hand_gesture.classifier import GestureClassifier
from hand_gesture.dataset import COLUMNS, LandmarkDataset
from hand_gesture.errors import DatasetError
from hand_gesture.features import HandShapeFeatures
from hand_gesture.labels import DANGEROUS_CONFUSIONS, Gesture, label_values
from kit_transfer.collect import KitHandLabel
from kit_transfer.train import DANGEROUS_CONFUSIONS as KIT_CONFUSIONS
from kit_transfer.train import KitTrainer

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _hand_maker():
    """구판 tests/synthetic.py 를 파일 경로로 불러온다 (모듈 이름 충돌 방지)."""
    path = os.path.join(ROOT, "tests", "synthetic.py")
    spec = importlib.util.spec_from_file_location("hg_synthetic_for_kit", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.make_hand


# 박스를 쥔 손은 주먹에 가깝고, 빈손은 편 손에 가깝다고 보고 두 모양을 쓴다
SHAPE_OF = {KitHandLabel.HOLDING_BOX: Gesture.CLOSED, KitHandLabel.EMPTY_HAND: Gesture.OPEN}


@pytest.fixture
def kit_csv(tmp_path):
    """라벨마다 6회차 × 30프레임짜리 합성 CSV."""
    make_hand = _hand_maker()
    rng = np.random.default_rng(0)
    path = tmp_path / "kit_hands.csv"
    session = 0
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(COLUMNS)
        for label, shape in SHAPE_OF.items():
            for s in range(6):
                for _ in range(30):
                    h = make_hand(shape, rng, left=(s % 2 == 0))
                    w.writerow([session, label.value, h.handedness, 1.0]
                               + list(np.asarray(h.landmarks).ravel())
                               + list(np.asarray(h.world).ravel()))
                session += 1
    return str(path)


@pytest.fixture
def config():
    c = GestureConfig.from_env()
    c.train = replace(c.train, augment_copies=0)   # 테스트는 증강 없이 빠르게
    return c


# ---- CSV 읽기 ----

def test_kit_라벨로_읽으면_두_라벨이_들어온다(kit_csv):
    samples = LandmarkDataset(kit_csv, labels=KitHandLabel).load()
    assert len(samples) == 360
    assert set(samples.labels) == {"HOLDING_BOX", "EMPTY_HAND"}
    assert {l: s for l, (_, s) in samples.stats().items()} == {"HOLDING_BOX": 6, "EMPTY_HAND": 6}


def test_구판_기본값으로_읽으면_kit_행이_전부_걸러진다(kit_csv):
    # 이게 train_model.py 가 멈추던 이유다. 기본 동작은 그대로 둔다
    with pytest.raises(DatasetError):
        LandmarkDataset(kit_csv).load()


def test_멤버_목록으로도_라벨을_줄_수_있다(kit_csv):
    samples = LandmarkDataset(kit_csv, labels=[KitHandLabel.HOLDING_BOX]).load()
    assert set(samples.labels) == {"HOLDING_BOX"}


# ---- 학습 ----

def test_두_라벨로_회차_단위_교차검증이_돌고_모델이_저장된다(kit_csv, config, tmp_path):
    out = str(tmp_path / "kit_rf.joblib")
    report = KitTrainer(config).run(kit_csv, out)
    assert report.labels == ["HOLDING_BOX", "EMPTY_HAND"]
    assert report.n_splits == 5
    assert report.accuracy > 0.9          # 두 모양이 뚜렷이 달라 쉽게 갈린다
    assert os.path.exists(out)


def test_저장한_모델을_다시_불러오면_같은_예측(kit_csv, config, tmp_path):
    out = str(tmp_path / "kit_rf.joblib")
    KitTrainer(config).run(kit_csv, out)

    samples = LandmarkDataset(kit_csv, labels=KitHandLabel).load()
    X = HandShapeFeatures().transform(samples.world, samples.handedness)

    loaded = GestureClassifier.load(out, label_enum=KitHandLabel)
    assert set(loaded.classes) == {KitHandLabel.HOLDING_BOX, KitHandLabel.EMPTY_HAND}

    again = GestureClassifier.load(out, label_enum=KitHandLabel)
    assert np.array_equal(loaded.predict_features(X), again.predict_features(X))


def test_kit_모델을_구판_라벨로_불러오면_거부한다(kit_csv, config, tmp_path):
    from hand_gesture.errors import ModelMismatchError
    out = str(tmp_path / "kit_rf.joblib")
    KitTrainer(config).run(kit_csv, out)
    with pytest.raises(ModelMismatchError):
        GestureClassifier.load(out)       # 기본값은 구판 Gesture


# ---- 위험한 혼동 ----

def test_kit_의_위험한_혼동은_빈손을_박스로_본_경우뿐(kit_csv, config, tmp_path):
    assert KIT_CONFUSIONS == ((KitHandLabel.EMPTY_HAND, KitHandLabel.HOLDING_BOX),)
    report = KitTrainer(config).run(kit_csv, str(tmp_path / "m.joblib"))
    text = report.format()
    assert "주먹" not in text              # 구판 문구가 섞이지 않는다
    for t, p, _ in report.dangerous():
        assert (t, p) == ("EMPTY_HAND", "HOLDING_BOX")


# ---- 구판 회귀 ----

def test_구판_기본값이_그대로다():
    assert LandmarkDataset("x").labels == {g.value for g in Gesture.trainable()}
    assert GestureClassifier().label_enum is Gesture
    assert label_values() == [g.value for g in Gesture.trainable()]
    assert DANGEROUS_CONFUSIONS[0] == (Gesture.CLOSED, Gesture.OPEN)
