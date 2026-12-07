import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from hand_gesture.dataset import LandmarkDataset  # noqa: E402
from hand_gesture.labels import Gesture  # noqa: E402
from synthetic import make_hand  # noqa: E402


@pytest.fixture
def rng():
    return np.random.default_rng(0)


@pytest.fixture
def synthetic_csv(tmp_path, rng):
    """라벨마다 4회차 × 40프레임, 회차마다 왼손/오른손을 번갈아 씀."""
    path = str(tmp_path / "gestures.csv")
    session = 0
    with LandmarkDataset(path).writer() as w:
        for g in Gesture.trainable():
            for k in range(4):
                for _ in range(40):
                    w.write(session, g.value, make_hand(g, rng, left=bool(k % 2)))
                session += 1
    return path
