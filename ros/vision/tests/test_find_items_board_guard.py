"""작업박스 골판지가 화면에 충분히 안 보이면(팔이 다른 자리) 재료를 찾지 않는다."""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "kitting"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import find_items as F  # noqa: E402
from handeye import HandEye  # noqa: E402
from settings import VisionSettings  # noqa: E402


def run(monkeypatch, side):
    """half-size 영상(960x540)에 side x side 골판지 덩어리 하나, 깊이는 평평한 면 600 mm."""
    def fake_board(c):
        m = np.zeros(c.shape[:2], np.uint8)
        m[100:100 + side, 100:100 + side] = 255
        return m
    monkeypatch.setattr(F, "cardboard_mask", fake_board)
    he = HandEye.load(VisionSettings.from_env().handeye_path, width=1920)
    bgr = np.zeros((1080, 1920, 3), np.uint8)
    depth = np.full((1080, 1920), 600, np.uint16)
    return F.detect(bgr, depth, he, [803.8, -92.4, 324.9], [-165.9, 10.4, -109.3], {})


def test_small_board_patch_is_refused_with_a_clear_reason(monkeypatch):
    with pytest.raises(RuntimeError, match="충분히 안 보입니다"):
        run(monkeypatch, 150)                      # 2.2만 px: 팔이 다른 자리를 볼 때 (정상 스캔은 약 10만)


def test_normal_sized_board_is_not_refused(monkeypatch):
    items, _ = run(monkeypatch, 330)               # 약 10.9만 px
    assert items == []                             # 재료가 없는 평평한 바닥이라 빈 목록
