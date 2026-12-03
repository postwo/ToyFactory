"""live_workbox 의 대시보드용 영상: 줄이기·비율·용량을 시험한다."""
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent)); sys.path.insert(0, str(HERE.parent / "kitting"))

from live_workbox import encode_for_dashboard  # noqa: E402


def _frame(w=1152, h=648):
    return np.random.default_rng(0).integers(0, 255, (h, w, 3), dtype=np.uint8)


def _size(data: bytes):
    h, w = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR).shape[:2]
    return w, h


def test_shown_frame_becomes_960x540():
    assert _size(encode_for_dashboard(_frame(), 960, 70)) == (960, 540)


def test_small_frame_is_not_enlarged():
    assert _size(encode_for_dashboard(_frame(640, 360), 960, 70)) == (640, 360)


def test_lower_quality_is_smaller():
    f = _frame()
    assert len(encode_for_dashboard(f, 960, 40)) < len(encode_for_dashboard(f, 960, 90))
