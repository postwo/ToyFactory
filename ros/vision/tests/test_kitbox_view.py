"""live_workbox 키트박스 모드: 칸 글자, 칸 안 재료 이름 붙이기 (합성 색)."""
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "kitting"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import kitbox_view as V  # noqa: E402
import live_workbox as L  # noqa: E402


def lab_img(bgr):
    img = np.full((40, 40, 3), bgr, np.uint8)
    return cv2.cvtColor(img, cv2.COLOR_BGR2LAB).astype(float), cv2.cvtColor(img, cv2.COLOR_BGR2HSV)


def grid_uv():
    uu, vv = np.meshgrid(np.arange(40), np.arange(40))
    return np.column_stack([uu.ravel(), vv.ravel()]).astype(float)


def test_label_override_for_slots():
    assert L.label_of({"label": "3번 비어 있음", "fruit": "", "x": 1, "y": 2}) == "3번 비어 있음"
    assert "포도" in L.label_of({"fruit": "grape", "x": 1, "y": 2})          # 작업박스 항목은 그대로


def test_white_slot_has_no_item_pixels():
    lab, hsv = lab_img((235, 235, 235))
    assert V.name_slot_item(lab, hsv, grid_uv(), {"orange": np.array([[150, 160, 175]])})[0] == ""


def test_colored_slot_gets_the_closest_reference_name():
    lab, hsv = lab_img((40, 120, 220))                                          # 주황
    med = np.median(lab.reshape(-1, 3), 0)
    name, status, dist = V.name_slot_item(lab, hsv, grid_uv(), {"orange": np.array([med]), "grape": np.array([[117, 136, 108]])})
    assert name == "orange" and status == "ok" and dist < 1.0


def test_far_color_is_not_named():
    lab, hsv = lab_img((40, 120, 220))
    name, status, _ = V.name_slot_item(lab, hsv, grid_uv(), {"grape": np.array([[117, 136, 108]])})
    assert name == "" and status == "uncertain"


def test_parse_tcp():
    assert L.parse_tcp("220.6, -540.6,368.7,175.8,6.7,85.1") == ([220.6, -540.6, 368.7], [175.8, 6.7, 85.1])
    import pytest
    with pytest.raises(ValueError):
        L.parse_tcp("1,2,3")


class Box:
    def __init__(self, name, conf, box):
        self.name, self.conf, self.box = name, conf, box


def slot_entries(n=5):
    return [{"id": k + 1, "slot": k + 1, "fruit": "", "status": "ok", "label": f"{k + 1}번 비어 있음", "occupied": False,
             "x": 0.0, "y": 0.0, "px": [500.0, 900.0 - 100.0 * k], "color_dist": 0.0} for k in range(n)]


def test_yolo_claims_nearest_slot_even_when_color_said_empty():
    out = V.merge_yolo(slot_entries(), [Box("용과", 0.8, (470, 770, 530, 830))])      # 3번 칸 (500, 700) 근처는 아님, 2번 (500,800)
    assert out[1]["fruit"] == "dragonfruit" and out[1]["occupied"] is True and "2번 용과" in out[1]["label"]
    assert len(out) == 5


def test_yolo_far_from_any_slot_is_listed_on_its_own():
    out = V.merge_yolo(slot_entries(), [Box("분홍딸기", 0.9, (1500, 100, 1560, 160))])
    assert len(out) == 6 and out[-1]["fruit"] == "strawberry" and out[-1]["x"] is None


def test_low_confidence_does_not_override_the_slot_name():
    out = V.merge_yolo(slot_entries(), [Box("용과", 0.45, (470, 770, 530, 830))])
    assert out[1]["fruit"] == "" and len(out) == 5                      # 박스를 찾았을 때 낮은 신뢰도 검출은 칸 밖이든 안이든 내지 않는다
    out = V.merge_yolo([], [Box("용과", 0.65, (470, 770, 530, 830)), Box("용과", 0.75, (100, 100, 160, 160))])
    assert len(out) == 1 and out[0]["status"] == "ok"                   # 박스를 못 찾았을 때도 0.7 미만은 오검출이라 내지 않는다


def test_without_a_box_fit_only_yolo_detections_are_shown():
    out = V.merge_yolo([], [Box("레몬", 0.75, (100, 100, 200, 200)), Box("모르는이름", 0.9, (0, 0, 10, 10))])
    assert [e["fruit"] for e in out] == ["lemon"] and out[0]["status"] == "ok"


def test_two_detections_do_not_claim_the_same_slot():
    out = V.merge_yolo(slot_entries(), [Box("용과", 0.8, (470, 770, 530, 830)), Box("레몬", 0.75, (480, 780, 520, 820))])
    assert out[1]["fruit"] == "dragonfruit" and len(out) == 6


def test_merge_without_detections_needs_no_camera_server_package():
    e = slot_entries()
    assert V.merge_yolo(e, []) == e and V.merge_yolo([], []) == []


def test_dark_grey_box_is_not_a_starfruit():
    import find_items as F
    refs = F.load_refs()
    grey = np.full((200, 300, 3), (60, 60, 60), np.uint8)                    # 어두운 금속 (2026-12-01 오검출: 채도 40, 밝기 67)
    assert not V.color_matches(grey, (50, 50, 250, 150), "starfruit", refs)
    out = V.merge_yolo([], [Box("스타프루트", 0.72, (50, 50, 250, 150))], color=grey, refs=refs)
    assert out == []


def test_real_colored_item_passes_the_color_check():
    import find_items as F
    refs = F.load_refs()
    ref = np.median(np.atleast_2d(refs["orange"]), 0)
    lab = np.full((200, 300, 3), ref, np.uint8)                              # 기준 색 그대로의 이미지 (Lab → BGR)
    bgr = cv2.cvtColor(lab, cv2.COLOR_LAB2BGR)
    assert V.color_matches(bgr, (50, 50, 250, 150), "orange", refs)


# ---- KitboxLive: 칸·빨간 선을 영상 흐름으로 따라가고, 겹치지 않는 새 맞춤은 받지 않는다
def textured(shift_x=0, shift_y=0, w=1280, h=720):
    rng = np.random.default_rng(3)
    base = cv2.GaussianBlur(rng.integers(0, 255, (h + 400, w + 400), dtype=np.uint8), (0, 0), 3)
    base = cv2.normalize(base, None, 0, 255, cv2.NORM_MINMAX)
    img = base[200 - shift_y:200 - shift_y + h, 200 - shift_x:200 - shift_x + w]
    return cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)


def ring_outline(dx=0.0, dy=0.0):
    """칸 5개를 둘러싼 직사각형 선 (1080p 좌표). 위·아래 변과 양 끝."""
    pts = [[620.0 + 760.0 * t / 19 + dx, 600.0 + dy] for t in range(20)] + [[620.0 + 760.0 * t / 19 + dx, 800.0 + dy] for t in range(20)]
    pts += [[620.0 + dx, 600.0 + 200.0 * t / 9 + dy] for t in range(10)] + [[1380.0 + dx, 600.0 + 200.0 * t / 9 + dy] for t in range(10)]
    return pts


def geom_at(stamp, dx=0.0, dy=0.0, src=None, score=3.5):
    slots = [{"slot": k + 1, "id": k + 1, "x": 0.0, "y": 0.0, "px": [1300.0 - 150.0 * k + dx, 700.0 + dy]} for k in range(5)]
    return {"slots": slots, "outline": ring_outline(dx, dy), "summary": {"score_px": score}, "src": src, "stamp": stamp}


def live_box(shifts=(), start=None):
    kl = V.KitboxLive(L.Tracker)
    f0 = textured(0, 0)
    kl.add_frame(f0, L.Tracker.gray_of(f0))
    kl.on_result(([], {"geom": geom_at(1, src=f0)}, "", None, f0))
    for sx in shifts:
        f = textured(sx, 0)
        kl.add_frame(f, L.Tracker.gray_of(f))
    return kl, f0


def test_slots_and_outline_follow_the_camera_motion_as_one_rigid_box():
    kl, _ = live_box()
    before = {e["slot"]: e["px"][0] for e in kl.box.slots()}
    o0 = kl.box.outline()
    kl2, _ = live_box([6, 12, 18, 24, 30])                          # 영상이 오른쪽으로 30 px (1280 기준) = 1080p 기준 45 px
    after = {e["slot"]: e["px"][0] for e in kl2.box.slots()}
    assert len(after) == 5 and abs(np.mean([after[k] - before[k] for k in after]) - 45) < 8
    o1 = kl2.box.outline()
    assert len(o1) == len(o0) == 60
    w0 = max(e["px"][0] for e in o0) - min(e["px"][0] for e in o0)
    w1 = max(e["px"][0] for e in o1) - min(e["px"][0] for e in o1)
    assert abs(w1 - w0) < 6                                          # 모양(크기)이 유지된다: 점들이 흩어지지 않는다


def test_box_rotates_rigidly_with_the_camera():
    kl = V.KitboxLive(L.Tracker)
    base = textured(0, 0)
    kl.add_frame(base, L.Tracker.gray_of(base))
    kl.on_result(([], {"geom": geom_at(1, src=base)}, "", None, base))
    ang = 8.0
    for i in range(1, 9):
        M = cv2.getRotationMatrix2D((640, 360), ang * i / 8, 1.0)
        f = cv2.warpAffine(base, M, (1280, 720), borderMode=cv2.BORDER_REPLICATE)
        kl.add_frame(f, L.Tracker.gray_of(f))
    M = cv2.getRotationMatrix2D((640 * 1.5, 360 * 1.5), ang, 1.0)       # 1080p 좌표의 정답 변환
    ref = np.array([[1300.0 - 150.0 * k, 700.0] for k in range(5)])
    truth = (M @ np.column_stack([ref, np.ones(5)]).T).T
    got = np.array([e["px"] for e in sorted(kl.box.slots(), key=lambda e: e["slot"])])
    assert len(got) == 5 and np.max(np.linalg.norm(got - truth, axis=1)) < 12


def test_box_is_hidden_when_it_is_not_fully_in_view():
    kl = V.KitboxLive(L.Tracker)
    f0 = textured(0, 0)
    kl.add_frame(f0, L.Tracker.gray_of(f0))
    kl.on_result(([], {"geom": geom_at(1, dx=400.0, src=f0)}, "", None, f0))      # 선 오른쪽 끝이 x 1780 (화면 폭 1920)
    assert len(kl.box.slots()) == 5 and len(kl.box.outline()) == 60
    for i in range(1, 25):
        f = textured(6 * i, 0)                                      # 영상이 오른쪽으로 144 px (1080p 기준 216 px) → 선 끝이 1996 으로 화면 밖
        kl.add_frame(f, L.Tracker.gray_of(f))
    assert kl.box.slots() == [] and kl.box.outline() == []
    assert kl.header("x", True, []).startswith("x │ 키트박스: 못 찾음")


def test_collapsed_tracking_hides_the_box_instead_of_stacking_labels():
    kl, _ = live_box()
    assert len(kl.box.slots()) == 5
    for e in kl.box.tr.entries:                                       # 점들이 한 곳으로 몰렸다 (2026-12-01 그리퍼를 돌릴 때)
        e["px"] = [1100.0, 400.0]
    kl.box._memo = (None, None)
    assert kl.box.slots() == [] and kl.box.outline() == []


def test_new_fit_that_overlaps_is_adopted_and_one_that_does_not_is_rejected():
    kl, f0 = live_box()
    kl.on_result(([], {"geom": geom_at(2, dx=10, src=f0)}, "", None, f0))      # 10 px 차이 (칸 간격 150 의 절반 이내): 받는다
    assert kl.rejected == 0 and abs(sorted(kl.box.slots(), key=lambda e: e["slot"])[0]["px"][0] - 1310.0) < 4
    kl.on_result(([], {"geom": geom_at(3, dx=300, src=f0)}, "", None, f0))     # 300 px 어긋남: TCP 가 틀려진 뒤의 가짜 박스
    assert kl.rejected == 1 and abs(sorted(kl.box.slots(), key=lambda e: e["slot"])[0]["px"][0] - 1310.0) < 4
    kl.on_result(([], {"geom": geom_at(3, dx=300, src=f0)}, "", None, f0))     # 같은 도장은 다시 보지 않는다
    assert kl.rejected == 1


def test_poorly_fitted_box_is_never_adopted():
    kl = V.KitboxLive(L.Tracker)
    f0 = textured(0, 0)
    kl.add_frame(f0, L.Tracker.gray_of(f0))
    kl.on_result(([], {"geom": geom_at(5, src=f0, score=8.5)}, "", None, f0))
    assert kl.box.slots() == []                                         # 점수 6 초과: 받지 않는다


def test_first_fit_is_taken_when_nothing_is_tracked():
    kl = V.KitboxLive(L.Tracker)
    f0 = textured(0, 0)
    kl.add_frame(f0, L.Tracker.gray_of(f0))
    kl.on_result(([], {"geom": None}, "찾는 중", None, f0))
    assert kl.box.slots() == []
    kl.on_result(([], {"geom": geom_at(5, src=f0)}, "", None, f0))
    assert len(kl.box.slots()) == 5


# ---- 검출 깜빡임 방지
def det(fruit="strawberry", conf=0.9, px=(800.0, 700.0)):
    return {"fruit": fruit, "conf": conf, "px": list(px)}


def live_with_frame():
    kl = V.KitboxLive(L.Tracker)
    f0 = textured(0, 0)
    kl.add_frame(f0, L.Tracker.gray_of(f0))
    return kl, f0


def test_detection_survives_one_missed_result_then_expires():
    kl, f0 = live_with_frame()
    kl.on_result(([det()], {}, "", None, f0), now=0.0)
    kl.on_result(([], {}, "", None, f0), now=0.2)                  # YOLO 가 한 번 놓침: 유지
    assert len(kl.entries(f0)) == 1
    kl.on_result(([det()], {}, "", None, f0), now=0.4)
    assert len(kl.entries(f0)) == 1
    kl.on_result(([], {}, "", None, f0), now=0.6)
    kl.on_result(([], {}, "", None, f0), now=2.0)                  # 1.2 초 넘게 없음: 사라진다
    assert kl.entries(f0) == []


def test_weak_new_detection_needs_a_second_confirmation():
    kl, f0 = live_with_frame()
    kl.on_result(([det(conf=0.72)], {}, "", None, f0), now=0.0)
    assert kl.entries(f0) == []                                     # 한 번 잡힌 약한 검출은 아직 안 보인다
    kl.on_result(([det(conf=0.74, px=(810.0, 705.0))], {}, "", None, f0), now=0.2)
    assert len(kl.entries(f0)) == 1                                 # 이어져서 두 번째 확인
    kl2, g0 = live_with_frame()
    kl2.on_result(([det(conf=0.95)], {}, "", None, g0), now=0.0)
    assert len(kl2.entries(g0)) == 1                                # 신뢰도가 높으면 바로


def test_different_fruit_or_far_detection_is_not_merged():
    kl, f0 = live_with_frame()
    kl.on_result(([det("strawberry", 0.95)], {}, "", None, f0), now=0.0)
    kl.on_result(([det("kiwi", 0.95)], {}, "", None, f0), now=0.2)
    assert sorted(e["fruit"] for e in kl.dets.entries) == ["kiwi", "strawberry"]


# ---- 손가락 사이(쥔 재료) 색 인식
def held_image(bgr, patch_only=False):
    img = np.full((1080, 1920, 3), (200, 200, 200), np.uint8)                 # 무채색 배경
    if patch_only:
        img[520:700, 820:1000] = bgr
    else:
        img[350:760, 700:1150] = bgr
    return img


def bgr_of_ref(name):
    import find_items as F
    ref = np.median(np.atleast_2d(F.load_refs()[name]), 0)
    return cv2.cvtColor(np.full((1, 1, 3), ref, np.uint8), cv2.COLOR_LAB2BGR)[0, 0]


def test_held_strawberry_is_named_by_color():
    import find_items as F
    d = V.held_det(held_image(bgr_of_ref("strawberry")), F.load_refs())
    assert d is not None and d["fruit"] == "strawberry" and d["held"] and d["conf"] == 0.9 and "딸기" in d["label"]


def test_grey_between_fingers_is_not_a_held_item():
    import find_items as F
    assert V.held_det(held_image((90, 90, 90)), F.load_refs()) is None
    assert V.held_det(np.full((1080, 1920, 3), (200, 200, 200), np.uint8), F.load_refs()) is None


def test_small_colored_patch_is_not_a_held_item():
    import find_items as F
    img = np.full((1080, 1920, 3), (200, 200, 200), np.uint8)
    img[560:660, 860:960] = bgr_of_ref("orange")                               # 가운데 칸을 다 못 채우는 작은 덩어리
    assert V.held_det(img, F.load_refs()) is None


def test_held_detection_label_is_shown_for_free_detections():
    d = {"fruit": "strawberry", "conf": 0.9, "px": [900.0, 600.0], "held": True, "label": "딸기 (색)"}
    out = V.merge_dets([], [d])
    assert out[0]["label"] == "딸기 (색)" and out[0]["source"] == "color"


def test_header_separates_topics_with_bars():
    kl = V.KitboxLive(L.Tracker)
    slots = [{"slot": k + 1, "px": [0.0, 0.0]} for k in range(5)]
    h = kl.header("TCP 지정", True, slots + [{"fruit": "kiwi", "px": [0.0, 0.0]}])
    assert h == "TCP 지정 │ 키트박스: 칸 5개 │ 재료(칸 밖): 1개 │ YOLO"
    assert kl.header("scan_kitbox_r", False, []) == "scan_kitbox_r │ 키트박스: 못 찾음 │ 재료(칸 밖): 없음"
    kl.note = "초록 띠·맞춤 점수"                                       # 못 찾은 이유는 키트박스 항목 안에, 제목 맨 끝에는 붙이지 않는다
    assert kl.header("TCP 지정", True, []) == "TCP 지정 │ 키트박스: 못 찾음 (초록 띠·맞춤 점수) │ 재료(칸 밖): 없음 │ YOLO"


# ---- 흰 배경 위의 흰 물체(LIMO 흰 판)를 용과로 보는 오검출
def scene(bg_bgr, box=(850, 900, 970, 1030)):
    img = np.full((1080, 1920, 3), bg_bgr, np.uint8)
    img[box[1]:box[3], box[0]:box[2]] = (235, 235, 235)                      # 흰 물체
    return img


def test_white_item_on_white_background_is_dropped_when_outside_a_slot():
    import find_items as F
    refs = F.load_refs()
    white_bg = scene((225, 225, 225))
    dets = V.dets_from_boxes([Box("용과", 0.74, (850, 900, 970, 1030))], white_bg, refs)
    assert dets and dets[0]["white_bg"] is True
    assert V.merge_dets([], dets) == []                                       # 칸이 없으면(칸 밖) 버린다


def test_white_item_on_cardboard_is_kept():
    import find_items as F
    refs = F.load_refs()
    board = scene((60, 120, 170))                                             # 골판지 같은 갈색
    dets = V.dets_from_boxes([Box("용과", 0.74, (850, 900, 970, 1030))], board, refs)
    assert dets and dets[0]["white_bg"] is False
    assert len(V.merge_dets([], dets)) == 1


def test_white_item_inside_a_slot_is_still_claimed():
    import find_items as F
    refs = F.load_refs()
    dets = V.dets_from_boxes([Box("용과", 0.74, (470, 770, 530, 830))], scene((225, 225, 225), (470, 770, 530, 830)), refs)
    assert dets[0]["white_bg"] is True
    out = V.merge_dets(slot_entries(), dets)
    assert out[1]["fruit"] == "dragonfruit" and len(out) == 5                  # 2번 칸이 이름을 가져가고 칸 밖 항목은 늘지 않는다


def test_overlapping_boxes_of_different_names_leave_only_the_most_confident_label():
    boxes = [Box("키위", 0.80, (100, 100, 220, 220)), Box("스타프루트", 0.91, (105, 98, 224, 222)), Box("딸기", 0.9, (600, 100, 700, 200))]
    kept = V.dedupe_boxes(boxes)
    assert [b.name for b in kept] == ["스타프루트", "딸기"] or sorted(b.name for b in kept) == ["딸기", "스타프루트"]
    assert len(kept) == 2


# ---- 2026-12-03: 칸에 재료가 들어가 새 맞춤이 기준(6 px)을 못 넘어도, 같은 자세로 돌아오면 기억한 박스를 다시 그린다
def test_remembered_box_is_drawn_again_after_the_arm_returns():
    kl, _ = live_box()
    good = kl.good
    assert good is not None and not kl.restored
    kl2 = V.KitboxLive(L.Tracker)                                     # 팔이 떠났다 돌아왔다: 새 추적
    kl2.restore(good)
    f = textured(0, 0)
    kl2.add_frame(f, L.Tracker.gray_of(f))
    assert len(kl2.box.slots()) == 5 and kl2.restored
    assert "(이전 맞춤)" in kl2.header("x", True, kl2.entries(f))
    kl2.on_result(([], {"geom": geom_at(2, src=f, score=9.4)}, "", None, f))     # 재료가 들어가 점수 9.4: 받지 않는다
    assert kl2.restored and len(kl2.box.slots()) == 5


def test_good_new_fit_replaces_the_remembered_box():
    kl, _ = live_box()
    kl2 = V.KitboxLive(L.Tracker)
    kl2.restore(kl.good)
    f = textured(0, 0)
    kl2.add_frame(f, L.Tracker.gray_of(f))
    kl2.on_result(([], {"geom": geom_at(2, dx=4.0, src=f)}, "", None, f))        # 겹치는 잘 맞은 맞춤: 바로 받는다
    assert not kl2.restored


def test_box_moved_far_replaces_the_remembered_box_after_a_few_good_fits():
    kl, _ = live_box()
    kl2 = V.KitboxLive(L.Tracker)
    kl2.restore(kl.good)
    f = textured(0, 0)
    kl2.add_frame(f, L.Tracker.gray_of(f))
    for i in range(V.RESTORED_REPLACE_AFTER):                         # LIMO 가 옮겨졌다: 잘 맞은 새 맞춤이 계속 다른 자리
        assert kl2.restored
        kl2.on_result(([], {"geom": geom_at(10 + i, dy=-150.0, src=f)}, "", None, f))
    assert not kl2.restored and abs(kl2.box.slots()[0]["px"][1] - 550.0) < 5


def test_fit_up_to_10px_is_taken_only_when_the_arm_is_confirmed_at_the_pose():
    for arm_at, want in ((False, 0), (True, 5)):
        kl = V.KitboxLive(L.Tracker)
        kl.arm_at = arm_at
        f = textured(0, 0)
        kl.add_frame(f, L.Tracker.gray_of(f))
        kl.on_result(([], {"geom": geom_at(1, src=f, score=9.35)}, "", None, f))
        assert len(kl.box.slots()) == want
