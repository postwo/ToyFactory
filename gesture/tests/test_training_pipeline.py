import pytest
from hand_gesture.classifier import GestureClassifier
from hand_gesture.config import CollectConfig, TrainConfig
from hand_gesture.errors import ModelMismatchError
from hand_gesture.collection import CollectState, SampleCollector
from hand_gesture.dataset import LandmarkDataset
from hand_gesture.errors import DatasetError
from hand_gesture.evaluation import SessionCrossValidator
from hand_gesture.features import HandShapeFeatures, LandmarkAugmenter
from hand_gesture.labels import Action, Gesture
from hand_gesture.pipeline import GestureRecognizer
from synthetic import make_hand


def train(samples):
    ex = HandShapeFeatures()
    return GestureClassifier(ex).fit(ex.transform(samples.world, samples.handedness), samples.labels)


def test_dataset_roundtrip(synthetic_csv):
    ds = LandmarkDataset(synthetic_csv)
    s = ds.load()
    assert len(s) == len(Gesture.trainable()) * 4 * 40
    assert s.stats()["OPEN"] == (160, 4)
    assert ds.next_session() == len(Gesture.trainable()) * 4


def test_session_cv_report(synthetic_csv):
    s = LandmarkDataset(synthetic_csv).load()
    cv = SessionCrossValidator(HandShapeFeatures(), TrainConfig(cv_splits=4))
    report = cv.evaluate(s, lambda: GestureClassifier(), LandmarkAugmenter(copies=1))
    assert report.n_splits == 4
    assert report.accuracy > 0.95
    assert "혼동 행렬" in report.format()


def test_cv_needs_two_sessions(tmp_path, rng):
    path = str(tmp_path / "one.csv")
    with LandmarkDataset(path).writer() as w:
        for g in (Gesture.OPEN, Gesture.CLOSED):
            for _ in range(5):
                w.write(0, g.value, make_hand(g, rng))
    with pytest.raises(DatasetError):
        SessionCrossValidator(HandShapeFeatures()).evaluate(LandmarkDataset(path).load(), GestureClassifier)


def test_save_load_predict(synthetic_csv, tmp_path, rng):
    clf = train(LandmarkDataset(synthetic_csv).load())
    path = str(tmp_path / "m.joblib")
    clf.save(path)
    loaded = GestureClassifier.load(path)
    assert loaded.version_warning is None
    pred = loaded.predict(make_hand(Gesture.POINT_SIDE, rng, left=True))
    assert pred.candidate is Gesture.POINT_SIDE and pred.probability > 0.5


def test_load_rejects_other_feature_version(synthetic_csv, tmp_path):
    path = str(tmp_path / "m.joblib")
    train(LandmarkDataset(synthetic_csv).load()).save(path)

    class Other(HandShapeFeatures):
        version = 99

    with pytest.raises(ModelMismatchError):
        GestureClassifier.load(path, extractor=Other())


class FakeDetector:
    """웹캠 대신 정해 둔 손 목록을 차례로 돌려줌."""

    def __init__(self, hands):
        self.hands = iter(hands)

    def detect(self, image, timestamp):
        h = next(self.hands)
        return [] if h is None else [h]


def test_recognizer_emits_command_once(synthetic_csv, rng):
    clf = train(LandmarkDataset(synthetic_csv).load())
    hands = [make_hand(Gesture.OPEN, rng) for _ in range(15)] + [None] * 10
    rec = GestureRecognizer(FakeDetector(hands), clf)
    results = [rec.process(None, i / 30.0) for i in range(len(hands))]
    commands = [(i, r.command.action) for i, r in enumerate(results) if r.command is not None]
    assert commands == [(6, Action.START), (21, Action.NONE)]
    assert results[6].latency == pytest.approx(6 / 30.0)


class FakeWriter:
    def __init__(self):
        self.rows = []

    def write(self, session, label, hand):
        self.rows.append((session, label))

    def flush(self):
        pass


def test_collector_countdown_then_records(rng):
    w = FakeWriter()
    c = SampleCollector(w, first_session=5, config=CollectConfig(count=3, delay=1.0))
    hand = make_hand(Gesture.OPEN, rng)
    c.start("OPEN", now=0.0)
    assert c.update(hand, 0.5) is None and c.state is CollectState.COUNTDOWN
    assert c.update(None, 1.1) is None          # 손이 안 보이면 저장 안 함
    c.update(hand, 1.2)
    c.update(hand, 1.3)
    result = c.update(hand, 1.4)
    assert result.session == 5 and result.saved == 3
    assert w.rows == [(5, "OPEN")] * 3
    assert c.session == 6 and not c.busy


def test_custom_estimator_is_used(synthetic_csv):
    from sklearn.ensemble import RandomForestClassifier
    s = LandmarkDataset(synthetic_csv).load()
    ex = HandShapeFeatures()
    est = RandomForestClassifier(n_estimators=10)
    clf = GestureClassifier(ex, est).fit(ex.transform(s.world, s.handedness), s.labels)
    assert clf.estimator is est and len(est.estimators_) == 10


def test_recognizer_ok_sign_command_only_after_two_seconds(synthetic_csv, rng):
    clf = train(LandmarkDataset(synthetic_csv).load())
    n = 90                                       # 30fps로 3초
    rec = GestureRecognizer(FakeDetector([make_hand(Gesture.OK_SIGN, rng) for _ in range(n)]), clf)
    results = [rec.process(None, i / 30.0) for i in range(n)]
    fired = [(i, r.command.action) for i, r in enumerate(results) if r.command is not None]
    assert len(fired) == 1 and fired[0][1] is Action.MODE_SWITCH
    assert fired[0][0] / 30.0 >= 2.0
