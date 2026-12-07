"""키트박스에 놓는 높이: 블루베리 기준, 다른 재료는 2 mm 더 높게. 키트박스 칸 위치 보정(PLACE_OFFSETS)도 확인한다."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "kitting"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pick_item as P  # noqa: E402
import place_item as PL  # noqa: E402


def test_blueberry_base_height_and_others_two_mm_higher():
    assert PL.place_z("blueberry") == 82.0
    for fruit in P.FRUITS:
        if fruit != "blueberry":
            assert PL.place_z(fruit) == PL.place_z("blueberry") + 2.0, fruit


def test_unknown_item_check_height_is_the_higher_one():
    assert PL.PLACE_Z == 84.0
    assert PL.PLACE_Z >= 82.0


def test_place_floor_is_not_below_the_height_the_user_checked():
    import run_kitting as R
    assert R.PLACE_MIN_Z == 82.0
    assert all(PL.place_z(f) >= R.PLACE_MIN_Z for f in P.FRUITS)      # 놓는 높이가 하한보다 낮은 재료가 없다



def test_per_slot_place_offsets_from_2026_11_30_hover_check(monkeypatch):
    import run_kitting as R
    monkeypatch.delenv("FR5_KITBOX_PLACE_OFFSET", raising=False)
    # 2026-12-02: 사용자가 그리퍼 나사 중점을 박스 중심선에 맞춰 확인한 x, 실제로 잘 들어간 자리로 정한 y (5번은 파인애플이 끝 벽에 붙어 y +8 보정)
    # 2026-12-03: 4·5번은 초록 선 기준 빈 박스 칸 찾기와 사용자가 확인한 놓는 자리의 차이로 바꿨다
    # 2026-12-04: 아침/밤 값은 light_profile.py. 어느 쪽을 골라 두었든 통과해야 한다
    assert R.PLACE_OFFSETS_MORNING == {1: (-14.0, -12.5), 2: (-10.0, -12.5), 3: (-10.0, -12.5), 4: (-16.0, -15.5), 5: (-19.0, -12.6)}
    for table, shift, slot_shift, want in (
            (R.PLACE_OFFSETS_MORNING, (3.0, 2.0), {1: (2.0, 0.0)}, [(-9.0, -10.5), (-7.0, -10.5), (-7.0, -10.5), (-13.0, -13.5), (-16.0, -10.6)]),
            (R.PLACE_OFFSETS_EVENING, (0.0, 0.0), {}, [(-1.0, -12.5), (-1.1, -12.5), (-1.1, -12.5), (-1.1, -15.5), (-1.1, -12.6)])):
        monkeypatch.setattr(R, "PLACE_OFFSETS", table)
        monkeypatch.setattr(R, "PLACE_SHIFT", shift)
        monkeypatch.setattr(R, "SLOT_SHIFT", slot_shift)
        assert [R.place_offset(n) for n in (1, 2, 3, 4, 5)] == want
    monkeypatch.setenv("FR5_KITBOX_PLACE_OFFSET", "1,2")          # 환경 변수는 모든 칸을 덮어쓴다
    assert R.place_offset(3) == (1.0, 2.0)


def test_slot_targets_reproduce_the_positions_the_user_aligned():
    """12-02 칸 찾기(박스 방향 90.3°) + 보정 = 사용자가 scan 자세와 같은 화면에서 나사 중점을 박스 중심선 위에 맞춘 x (0.15 mm 안).
    y 는 사용자가 가로만 맞췄고 긴 방향은 실제로 잘 들어간 자리 평균이라 여기서는 확인하지 않는다."""
    import run_kitting as R
    fit_x = {1: 550.1, 2: 549.9, 3: 549.7, 4: 549.5, 5: 549.3}
    aligned_x = {1: 536.1, 2: 539.9, 3: 539.7, 4: 539.5, 5: 539.3}
    for n in range(1, 4):      # 4·5번은 12-03 에 새 칸 찾기 기준으로 다시 맞췄다 (아래 시험)
        assert abs(fit_x[n] + R.PLACE_OFFSETS_MORNING[n][0] - aligned_x[n]) < 0.15, n


def test_slot4_5_targets_reproduce_the_2026_12_03_user_positions():
    """12-03 14:26 빈 박스 칸 찾기 + 보정 = 사용자가 확인한 놓는 자리 (4번 544.0,-581.0 / 5번 541.5,-534.6)."""
    import run_kitting as R
    fit = {4: (560.0, -565.5), 5: (560.5, -522.0)}
    want = {4: (544.0, -581.0), 5: (541.5, -534.6)}
    for n in (4, 5):
        dx, dy = R.PLACE_OFFSETS_MORNING[n]
        assert abs(fit[n][0] + dx - want[n][0]) < 0.05 and abs(fit[n][1] + dy - want[n][1]) < 0.05, n


def test_evening_offsets_reproduce_the_2026_12_04_user_positions():
    """12-04 저녁: 빈 박스 칸 찾기 + 보정 = 사용자가 z 110 에서 x 표시가 맞는다고 확인한 자리."""
    import run_kitting as R
    fit = {1: (548.7, -690.7), 2: (548.2, -650.7), 3: (547.6, -607.7), 4: (547.1, -564.2), 5: (546.5, -520.7)}
    want = {1: (547.7, -703.2), 2: (547.1, -663.2), 3: (546.5, -620.2), 4: (546.0, -579.7), 5: (545.4, -533.3)}
    for n in fit:
        dx, dy = R.PLACE_OFFSETS_EVENING[n]
        assert abs(fit[n][0] + dx - want[n][0]) < 0.05 and abs(fit[n][1] + dy - want[n][1]) < 0.05, n
