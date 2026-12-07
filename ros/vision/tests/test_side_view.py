"""옆보기 카메라 모델: 아는 가짜 카메라로 만든 표본에서 목표를 되찾는지 본다."""
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "side_view"))

import camera_model  # noqa: E402

SIZE = (1280, 720)
CENTER = np.array([-682.0, -275.0, 215.0])


def fake_camera() -> camera_model.SideCameraModel:
    """작업점에서 450 mm 떨어져 아래에서 비스듬히 올려다보는 카메라."""
    eye = CENTER + np.array([350.0, 150.0, -240.0])
    forward = (CENTER - eye) / np.linalg.norm(CENTER - eye)
    right = np.cross(forward, [0.0, 0.0, 1.0])
    right /= np.linalg.norm(right)
    rotation = np.vstack([right, np.cross(forward, right), forward])
    rvec, _ = cv2.Rodrigues(rotation)
    return camera_model.SideCameraModel(1100.0, (640.0, 360.0), rvec, -rotation @ eye, 0.0)


def samples():
    return np.array([CENTER + [dx, dy, dz] for dx in (-25, 25) for dy in (-25, 25) for dz in (-15, 20)])


def test_fit_recovers_target_below_the_sampled_volume():
    camera, points = fake_camera(), samples()
    model = camera_model.fit(points, camera.project(points), SIZE)
    truth = np.array([-678.0, -271.0, 172.0])
    target = model.target_at(camera.project(truth)[0], truth[2])
    assert model.rms_px < 0.1
    assert np.linalg.norm(target - truth[:2]) < 0.5


def test_flat_samples_are_rejected():
    camera = fake_camera()
    points = samples()
    points[:, 2] = 215.0
    with pytest.raises(ValueError, match="평면"):
        camera_model.fit(points, camera.project(points), SIZE)


def test_uncertainty_grows_with_noise():
    camera, points = fake_camera(), samples()
    pixels = camera.project(points)
    tip = camera.project([-678.0, -271.0, 172.0])[0]
    small, _ = camera_model.uncertainty(points, pixels, SIZE, tip, 172.0, noise_px=0.3, trials=10)
    large, _ = camera_model.uncertainty(points, pixels, SIZE, tip, 172.0, noise_px=2.0, trials=10)
    assert small < large


def test_fit_accepts_columns_sliced_from_one_table():
    camera, points = fake_camera(), samples()
    table = np.hstack([points, camera.project(points)])
    model = camera_model.fit(table[:, :3], table[:, 3:], SIZE)
    assert model.rms_px < 0.1
    assert model.project(table[:, :3]).shape == (len(points), 2)
