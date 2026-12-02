"""2026-12-02: 칸 찾기가 칸 하나(약 44 mm)만큼 밀려 KITBOX_MOVED 로 멈춘 실제 값으로 시험한다."""
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent)); sys.path.insert(0, str(HERE.parent / "kitting"))

# 포도를 1번 칸에 넣은 뒤 다시 찾은 칸 (실행 기록 run_20261202_1144xx)
SLIPPED = [(555.8, -738.0), (556.8, -698.0), (557.8, -655.0), (558.8, -611.5), (559.9, -568.0)]
SEEN = [None, True, False, True, False]                  # 1번 '모름', 2·4번 '차 있음'
PLACED = {3: (555.4, -610.3), 1: (553.4, -693.2)}       # kitbox_placed.json: 블루베리 3번, 포도 1번


def test_real_one_slot_slip_is_fixed_and_lands_on_placed_slots():
    import run_kitting as R
    assert R.slot_slip(SLIPPED, SEEN, PLACED) == 1
    # 바로잡은 뒤에는 기존 검사(anchor_slots)를 멈추지 않고 지나간다
    import numpy as np
    pts = np.array(SLIPPED)
    fixed = [tuple(p) for p in pts + (pts[-1] - pts[0]) / 4]
    out = R.anchor_slots(fixed, PLACED, confirm=False)
    assert abs(out[0][1] - PLACED[1][1]) < 1.0 and abs(out[2][1] - PLACED[3][1]) < 1.0


def test_without_fix_the_old_check_still_stops():
    import run_kitting as R
    with pytest.raises(R.Stop):
        R.anchor_slots(SLIPPED, PLACED, confirm=False)


def test_no_slip_when_fit_matches_placed_slots():
    import run_kitting as R
    ok = [(553.4, -693.2), (554.3, -653.2), (555.2, -610.2), (556.2, -566.7), (557.1, -523.2)]
    assert R.slot_slip(ok, [False, False, True, False, False], {3: (555.4, -610.3)}) == 0


def test_shift_that_is_not_one_slot_still_stops():
    import run_kitting as R
    half = [(x, y - 22.0) for x, y in PLACED_ROW()]       # 반 칸 밀림: LIMO·박스가 움직였을 수 있다
    assert R.slot_slip(half, [True, False, True, False, False], PLACED) == 0


def test_occupancy_must_match_placed_slots():
    import run_kitting as R
    assert R.slot_slip(SLIPPED, [None, True, True, True, False], PLACED) == 0     # 넣지 않은 칸(2번)이 차 있음
    assert R.slot_slip(SLIPPED, [None, False, False, False, False], PLACED) == 0  # 넣은 칸이 비어 있음
    assert R.slot_slip(SLIPPED, [None, None, False, None, False], PLACED) == 0    # 사진으로 확인된 넣은 칸이 없음


def PLACED_ROW():
    return [(553.4, -693.2), (554.3, -653.2), (555.4, -610.3), (556.2, -566.7), (557.1, -523.2)]
