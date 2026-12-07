"""흰 과일(용과) 밑구멍 검출의 밝기 기준. 12-04 아침 역광에서 흰 면 밝기가 157 이었다."""
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "side_view"), str(ROOT / "kitting"), str(ROOT)]


def frame(face: int) -> np.ndarray:
    image = np.full((720, 1280, 3), face, np.uint8)
    cv2.ellipse(image, (964, 182), (19, 13), 0, 0, 360, (80, 80, 80), -1)
    return image


def test_hole_is_found_on_a_dim_white_face_in_the_morning(monkeypatch):
    import light_profile as L
    import webcam_check as W
    monkeypatch.setattr(W, "WHITE_FACE_MIN", L.PROFILES["morning"]["white_face_min"])
    found = W.find_white_hole(frame(157), np.array([959.6, 207.9]), W.WHITE_HALF_WIDE)
    assert found is not None and np.hypot(found[0] - 964, found[1] - 182) < 2


def test_night_profile_and_dark_surroundings_reject(monkeypatch):
    import light_profile as L
    import webcam_check as W
    monkeypatch.setattr(W, "WHITE_FACE_MIN", L.PROFILES["night"]["white_face_min"])
    assert W.find_white_hole(frame(157), np.array([959.6, 207.9]), W.WHITE_HALF_WIDE) is None
    monkeypatch.setattr(W, "WHITE_FACE_MIN", L.PROFILES["morning"]["white_face_min"])
    assert W.find_white_hole(frame(135), np.array([959.6, 207.9]), W.WHITE_HALF_WIDE) is None


def test_profile_is_chosen_by_environment(monkeypatch):
    import light_profile as L
    monkeypatch.setenv("FR5_LIGHT_PROFILE", "night")
    assert L.get("white_face_min") == 160 and L.get("place_shift") == (0.0, 0.0)
    monkeypatch.setenv("FR5_LIGHT_PROFILE", "noon")
    with pytest.raises(ValueError):
        L.name()
