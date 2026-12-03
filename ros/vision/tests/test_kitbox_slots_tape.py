"""키트박스 칸 찾기의 초록 띠 고르기 시험 (2026-11-30: 바닥 매트의 초록 띠를 박스 띠로 잘못 골라 점수에 벌점 24 px)."""
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "kitting"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import box_correct as B  # noqa: E402
import kitbox_slots as K  # noqa: E402

K_INTR = {"fx": 600.0, "fy": 600.0, "cx": 960.0, "cy": 540.0}
# 바로 아래를 보는 카메라: 주점 픽셀이 (500, -700) 에 닿는다
CAM = B.CameraPose(R=np.diag([1.0, -1.0, -1.0]), p=np.array([500.0, -700.0, 480.0]), k=K_INTR)


def green_image():
    img = np.full((1080, 1920, 3), 230, np.uint8)
    for x0, y0, x1, y1 in ((300, 700, 390, 712), (1500, 200, 1570, 214)):     # 면적 400~1400 px², 종횡비 2.5 이상: 7.5 와 5
        img[y0:y1, x0:x1] = (120, 120, 59)      # 실제 박스 초록 선 색 (HSV 90, 130, 120. 2026-12-03 실측 H 89~92)
    return img


def test_candidates_sorted_most_elongated_first_and_find_green_tape_keeps_old_meaning():
    c = K.green_tape_candidates(green_image())
    assert len(c) == 2
    assert c[0] == pytest.approx((345.0, 706.0), abs=3)             # 90x12 (종횡비 7.5) 가 70x14 (5) 보다 먼저
    assert K.find_green_tape(green_image()) == c[0]
    assert K.find_green_tape(np.full((1080, 1920, 3), 230, np.uint8)) is None


def test_tape_off_is_zero_on_end_wall_and_large_far_away():
    x, y, th, z = 500.0, -700.0, 90.0, 80.0
    u = np.array([np.cos(np.radians(th)), np.sin(np.radians(th))])
    n = np.array([-u[1], u[0]])

    def px(s, t):          # 박스 좌표 (s, t) 의 바닥 점 → 픽셀 (z 높이로 투영)
        w = np.array([x, y]) + s * u + t * n
        pc = (np.array([w[0], w[1], z]) - CAM.p) @ CAM.R
        return (K_INTR["fx"] * pc[0] / pc[2] + K_INTR["cx"], K_INTR["fy"] * pc[1] / pc[2] + K_INTR["cy"])

    assert K._tape_off(CAM, x, y, th, z, px(-7.0, 10.0)) == pytest.approx(0.0, abs=0.5)      # 끝벽 윗면 위
    far = K._tape_off(CAM, x, y, th, z, px(150.0, 120.0))                                   # 박스 밖 바닥 (매트 띠)
    assert far > K.TAPE_ACCEPT_MM


def test_fit_drops_tape_that_is_not_on_the_box_end_wall(monkeypatch):
    """가장 길쭉한 초록이 박스 끝벽 자리 밖이면 띠로 쓰지 않는다 (fit.tape_uv None, 벌점 없음)."""
    wrong = (1700.0, 100.0)
    monkeypatch.setattr(K, "green_tape_candidates", lambda color: [wrong])
    monkeypatch.setattr(K, "edge_distance", lambda color: np.zeros((1080, 1920), np.float32))
    monkeypatch.setattr(K, "white_mask", lambda color: np.ones((1080, 1920), bool))
    # 격자·최적화는 느리니 가장 좋은 점수가 한 점이 되게 점수를 단순화: 띠 항목만 본다
    calls = []

    def fake_score(dist, cam, params, white=None, tape_uv=None):
        calls.append(tape_uv)
        return float(abs(params[0] - 500.0) + abs(params[1] + 700.0) + abs(params[2] - 90.0)), 1.0
    monkeypatch.setattr(K, "_score", fake_score)
    fit = K.fit_box(np.zeros((1080, 1920, 3), np.uint8), CAM)
    assert fit.tape_uv is None
    assert calls[0] == wrong and calls[-1] is None             # 처음엔 그 덩어리로 맞추고, 끝벽 밖이라 띠 없이 다시 맞춘다


def test_tape_hue_excludes_starfruit_and_floor_mat_2026_12_03():
    """박스 초록 선은 H 89~92. 칸에 넣은 스타푸르트(H 36~40)와 바닥 매트(H 79~83)는 후보가 아니다.
    비스듬히 보인 띠(길쭉함 2.3)는 후보다 (예전 기준 2.5 에서 떨어져 박스가 한 칸 밀렸다)."""
    import cv2
    img = np.full((1080, 1920, 3), 255, np.uint8)
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)

    def paint(x, y, w, h, hue):
        hsv[y:y + h, x:x + w] = (hue, 130, 120)
    paint(650, 1030, 50, 22, 90)      # 박스 초록 선: 50x22 (길쭉함 2.3, 면적 1100)
    paint(700, 800, 60, 20, 38)       # 스타푸르트 색, 길쭉하게
    paint(100, 1000, 60, 20, 82)      # 바닥 매트 조각
    img = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)
    cands = K.green_tape_candidates(img)
    assert len(cands) == 1 and abs(cands[0][0] - 674.5) < 2 and abs(cands[0][1] - 1040.5) < 2
