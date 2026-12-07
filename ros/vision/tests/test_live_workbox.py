"""작업박스 인식 화면: 오버레이 그리기가 가볍고, 인식이 오래 걸려도 화면 루프가 멈추지 않는다 (카메라·로봇 없이)."""
import sys
import threading
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "kitting"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import live_workbox as L  # noqa: E402

ENTRIES = [{"fruit": "grape", "status": "ok", "px": [1170.0, 750.0], "x": 666.1, "y": -15.2},
           {"fruit": "orange", "status": "unsure", "px": [1100.0, 560.0], "x": 576.2, "y": 152.2},
           {"fruit": "", "status": "uncertain", "px": [800.0, 300.0], "x": 600.0, "y": 100.0}]


def test_overlay_only_paints_a_few_pixels_and_keeps_the_rest_of_the_frame():
    frame = np.full((720, 1280, 3), 90, np.uint8)
    ov = L.make_overlay(ENTRIES, "scan_workbox_r  재료 3개", L.find_font(21))
    shown = L.compose(frame, ov)
    assert shown.shape == (648, 1152, 3)
    painted = (shown != 90).any(-1).sum()
    assert 500 < painted < 0.1 * 648 * 1152            # 원·글자 정도만 칠한다
    # 원이 있는 자리(1080p 기준 1170, 750 → 표시 크기 702, 450) 근처에 초록색이 있다
    ring = shown[450 - 32:450 + 32, 702 - 32:702 + 32]
    assert ((ring[..., 1] > 150) & (ring[..., 0] < 80)).any()


def test_drawing_one_frame_is_cheap():
    frame = np.random.randint(0, 255, (720, 1280, 3), np.uint8)
    ov = L.make_overlay(ENTRIES * 3, "x", L.find_font(21))
    t = time.perf_counter()
    for _ in range(20):
        L.compose(frame, ov)
    per = (time.perf_counter() - t) / 20
    assert per < 0.02, f"{per * 1000:.1f} ms"          # 예전 한 번 27 ms 보다 훨씬 작아야 한다


def test_slow_recognition_does_not_block_the_display_loop():
    calls = []

    def slow():
        calls.append(time.monotonic())
        time.sleep(1.2)                                   # W.analyze + median 만큼
        return ENTRIES, {}, "", None
    rec = L.Recognizer(slow, 1.0)
    rec.start()
    ticks, t0 = 0, time.monotonic()
    while time.monotonic() - t0 < 2.5:
        rec.latest()
        ticks += 1
        time.sleep(0.01)                                  # 화면 루프 한 바퀴
    rec.stop()
    assert ticks > 150                                    # 인식 중에도 루프가 계속 돈다 (예전: 인식 동안 0바퀴)
    ver, res = rec.latest()
    assert ver >= 1 and res[0] == ENTRIES


def test_recognizer_keeps_the_last_result_when_work_has_nothing_new():
    seq = iter([(ENTRIES, {}, "", None), None, None])
    rec = L.Recognizer(lambda: next(seq, None), 0.05)
    rec.start(); time.sleep(0.4); rec.stop()
    ver, res = rec.latest()
    assert ver == 1 and res[0] == ENTRIES


def test_fast_median_depth_matches_nanmedian_within_a_few_mm():
    rng = np.random.default_rng(0)
    frames = [rng.integers(400, 900, (270, 480)).astype(np.uint16) for _ in range(5)]
    frames[1][:50] = 0; frames[3][20:80, :100] = 0; frames[0][:, :10] = 0       # 값 없음이 섞여 있다
    ds = np.stack(frames).astype(float); ds[ds == 0] = np.nan
    with np.errstate(all="ignore"):
        ref = np.nan_to_num(np.nanmedian(ds, 0))
    got = L.median_depth(frames).astype(float)
    assert np.abs(got - ref).max() < 250                # 짝수 개일 때 아래쪽 가운데 값 → 두 값의 반 차이
    odd = (np.stack(frames) != 0).sum(0) % 2 == 1
    assert np.allclose(got[odd], ref[odd])              # 홀수 개면 완전히 같다
    all_zero = np.stack(frames).sum(0) == 0
    assert (got[all_zero] == 0).all()


def _textured(h=270, w=480, seed=3):
    rng = np.random.default_rng(seed)
    img = (rng.random((h, w)) * 255).astype(np.uint8)
    import cv2
    return cv2.GaussianBlur(img, (0, 0), 2.0)


def _shift(gray, dx, dy):
    import cv2
    m = np.float32([[1, 0, dx], [0, 1, dy]])
    return cv2.warpAffine(gray, m, (gray.shape[1], gray.shape[0]), borderMode=cv2.BORDER_REFLECT)


def test_tracker_keeps_circles_on_the_items_while_the_view_moves():
    base = _textured()
    tr = L.Tracker()
    tokens = [object() for _ in range(8)]
    # 영상이 프레임마다 (+5, -3) px(1/4 크기)씩 움직인다 = 1080p 로는 (+20, -12)
    for i, t in enumerate(tokens):
        tr.add_frame(t, _shift(base, 5 * i, -3 * i))
    entries = [{"fruit": "grape", "status": "ok", "px": [800.0, 400.0], "x": 666.0, "y": -15.0},
               {"fruit": "kiwi", "status": "ok", "px": [1200.0, 700.0], "x": 700.0, "y": 150.0}]
    tr.reset(tokens[0], entries)                      # 인식은 첫 프레임에서 했고 지금은 8번째 프레임: 따라잡아야 한다
    for e, (u0, v0) in zip(tr.entries, [(800, 400), (1200, 700)]):
        assert abs(e["px"][0] - (u0 + 20 * 7)) < 8 and abs(e["px"][1] - (v0 - 12 * 7)) < 8


def test_tracker_follows_new_frames_after_the_result():
    base = _textured(seed=5)
    tr = L.Tracker()
    t0 = object(); tr.add_frame(t0, base)
    tr.reset(t0, [{"fruit": "lemon", "status": "unsure", "px": [960.0, 540.0], "x": 628.0, "y": -1.0}])
    for i in range(1, 6):
        tr.add_frame(object(), _shift(base, 4 * i, 2 * i))
    assert abs(tr.entries[0]["px"][0] - (960 + 16 * 5)) < 8 and abs(tr.entries[0]["px"][1] - (540 + 8 * 5)) < 8


def test_tracker_with_no_entries_is_a_noop():
    tr = L.Tracker()
    t0 = object(); tr.add_frame(t0, _textured())
    tr.reset(t0, [])
    tr.add_frame(object(), _textured(seed=9))
    assert tr.entries == []


def test_names_only_hides_the_coordinates():
    e = ENTRIES[0]
    assert "666" in L.label_of(e) and "666" not in L.label_of(e, names_only=True)


def _tracker_with(entries, seed=7):
    tr = L.Tracker()
    t0 = object(); tr.add_frame(t0, _textured(seed=seed))
    tr.reset(t0, entries)
    return tr, t0


def test_failed_recognition_keeps_following_the_previous_result_for_a_while():
    tr, t0 = _tracker_with(ENTRIES[:2])
    fail = ([], {}, "작업박스(골판지)가 화면에 충분히 안 보입니다", None, t0)
    last_ok, holding = L.apply_result(tr, fail, now=100.0, last_ok=95.0)
    assert holding and len(tr.entries) == 2 and last_ok == 95.0
    last_ok, holding = L.apply_result(tr, fail, now=111.0, last_ok=95.0)        # 15 초를 넘기면 비운다
    assert not holding and tr.entries == []


def test_empty_result_without_a_reason_clears_the_labels():
    tr, t0 = _tracker_with(ENTRIES[:2])
    _, holding = L.apply_result(tr, ([], {}, "", None, t0), now=10.0, last_ok=9.0)
    assert not holding and tr.entries == []


def test_new_detections_replace_the_held_ones():
    tr, t0 = _tracker_with(ENTRIES[:1])
    last_ok, holding = L.apply_result(tr, (ENTRIES[:2], {}, "", None, t0), now=50.0, last_ok=0.0)
    assert not holding and len(tr.entries) == 2 and last_ok == 50.0


def test_tracker_drops_items_that_leave_the_view():
    base = _textured(seed=11)
    tr = L.Tracker()
    t0 = object(); tr.add_frame(t0, base)
    tr.reset(t0, [{"fruit": "grape", "status": "ok", "px": [1850.0, 540.0], "x": 0.0, "y": 0.0},
                  {"fruit": "kiwi", "status": "ok", "px": [800.0, 500.0], "x": 0.0, "y": 0.0}])
    for i in range(1, 9):
        tr.add_frame(object(), _shift(base, -8 * i, 0))      # 영상이 왼쪽으로 가서 가운데 쪽 재료는 남고 오른쪽 가장자리 재료는 밀린다
    assert any(e["fruit"] == "kiwi" for e in tr.entries)
