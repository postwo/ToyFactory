"""키트박스 보기 (live_workbox.py 의 키트박스 모드): 영상 한 장에서 박스와 다섯 칸을 찾고, 칸 안 재료의 이름을 붙인다.

칸 찾기는 place_item.py 와 같은 kitbox_slots.find_slots 를 쓴다 (깊이 없이 컬러만). 팔이 --pose(기본 scan_kitbox_r)에 있어야 위치가 맞는다.
칸 안 재료 이름: 칸 안쪽에서 재료 색(채도 높고 밝은) 픽셀의 Lab 중앙값을 기준 색(workbox_colors.json)과 비교한다.
한계: 흰 재료(용과)는 흰 박스 바닥과 구분이 안 돼 비어 있다고 나온다 (kitbox_slots 와 같은 한계). 재료가 칸에 가려지거나 기울면 색이 어긋난다.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import List, Tuple

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))

import kitbox_slots as K  # noqa: E402

POSE = "scan_kitbox_r"
MAX_SCORE_PX = 10.0         # 맞춤 점수(작을수록 좋음)가 이보다 크면 키트박스가 아니라고 본다. 초록 띠가 박스 끝벽에서 보여야 한다는 조건과 함께 쓴다
                            # (2026-12-01 빈 박스 3.5~4.7, 칸 5개가 모두 차 있으면 재료 윤곽이 경계선에 섞여 8.5. 띠 없이 틀리게 맞춘 것 6.5, 16)
NAME_MAX_DIST = 9.0         # 칸 안 색이 기준 색과 이 안이면 ok (find_items.MAX_COLOR_DIST 와 같다)
NAME_UNSURE_DIST = 16.0     # 이 안이면 이름은 붙이되 unsure (pick_item.UNSURE_MAX_DIST 와 같다)
NAME_MIN_PIXELS = 30        # 재료 색 픽셀이 이보다 적으면 이름을 붙이지 않는다


def slot_inner_pixels(cam, fit, k: int, shape, inset_mm: float = 8.0) -> Tuple[np.ndarray, np.ndarray]:
    """k번째(0부터) 칸 안쪽 점들의 화면 좌표 (N,2) 와 칸 중심 화면 좌표 (2,)."""
    s0, s1 = K.slot_ranges()[k]
    ss, tt = np.meshgrid(np.arange(s0 + inset_mm, s1 - inset_mm + 1e-6, 1.5),
                         np.arange(-K.half_width(s0) + inset_mm, K.half_width(s0) - inset_mm + 1e-6, 1.5))
    wpt = fit.to_world(ss.ravel(), tt.ravel())
    uv = K._project(cam, np.column_stack([wpt, np.full(len(wpt), fit.rim_z)]))
    h, w = shape[:2]
    ok = np.isfinite(uv).all(1) & (uv[:, 0] >= 0) & (uv[:, 0] < w) & (uv[:, 1] >= 0) & (uv[:, 1] < h)
    cx, cy = fit.slots[k]
    c = K._project(cam, np.array([[cx, cy, fit.rim_z]]))[0]
    return uv[ok], c


def name_slot_item(color_lab: np.ndarray, hsv: np.ndarray, uv: np.ndarray, refs) -> Tuple[str, str, float]:
    """칸 안쪽 재료 색 픽셀로 (재료, 상태, 거리). 이름을 못 붙이면 ("", "uncertain", 거리)."""
    import pick_item as P
    if len(uv) == 0:
        return "", "uncertain", 0.0
    iu, iv = uv[:, 0].astype(int), uv[:, 1].astype(int)
    px = hsv[iv, iu].astype(float)
    sel = (px[:, 1] > K.EMPTY_MAX_SAT) & (px[:, 2] >= K.ITEM_MIN_VAL)
    if sel.sum() < NAME_MIN_PIXELS:
        return "", "uncertain", 0.0
    lab = np.median(color_lab[iv[sel], iu[sel]], axis=0)
    rank = P.color_rank(lab, refs)
    best, d1 = rank[0]
    if d1 <= NAME_MAX_DIST:
        return best, "ok", d1
    if d1 <= NAME_UNSURE_DIST:
        return best, "unsure", d1
    return "", "uncertain", d1


YOLO_CLAIM_CONF = 0.5       # 이 이상이면 가까운 칸의 이름을 YOLO 로 정한다 (색 판정이 달라도, 빈 칸으로 봐도)
YOLO_OK_CONF = 0.7          # 이 이상이면 ok, 아니면 unsure
YOLO_FREE_CONF = 0.7        # 칸 밖(또는 박스를 못 찾았을 때) 검출은 이 이상만 낸다 (알루미늄·LIMO 판의 구멍이 용과·스타푸르트 0.43~0.58 로 나온다. 실제 재료는 0.9 대, 2026-12-01 오검출 최대 0.65)
YOLO_SLOT_FRAC = 0.6        # 칸 중심 사이 화면 거리의 이 비율 안에 박스 가운데가 있어야 그 칸의 재료로 본다


def load_yolo():
    """팀 YOLO(runs/fruit10_v2, YoloDetector). 못 켜면 (None, 이유). ultralytics·torch 는 ~/.local 에 있다.
    PYTHONNOUSERSITE=1 이면 그 폴더가 안 보여서 경로를 넣는데, 맨 뒤에 붙이면 시스템의 오래된 sympy 가 먼저 잡혀 torch 가 추론 때 죽는다
    (2026-12-01) → 맨 앞에 넣는다. cv2 는 이미 불러온 뒤라 ~/.local 의 pip opencv(Qt 창 문제)로 바뀌지 않는다."""
    import os
    user_site = os.path.expanduser("~/.local/lib/python3.10/site-packages")
    if os.path.isdir(user_site) and user_site not in sys.path:
        sys.path.insert(0, user_site)
    try:
        from camera_server_path import ensure_camera_server_on_path
        ensure_camera_server_on_path()
        from glr_camera_server.yolo_detector import YoloDetector
        from settings import VisionSettings
        st = VisionSettings.from_env()
        det = YoloDetector(str(st.yolo_weights), st.yolo_conf)
        det.detect(np.zeros((144, 256, 3), np.uint8))          # 한 번 돌려 본다 (여기서 import 오류가 나면 지금 알린다)
        return det, ""
    except Exception as e:      # ultralytics 없음, 가중치 없음 등
        return None, f"{type(e).__name__}: {str(e)[:80]}"


YOLO_COLOR_MAX_DIST = 20.0  # 검출 상자 가운데 색이 그 재료의 기준 색과 이 이상 멀면 오검출로 버린다 (진짜 재료 8.3 이하, 2026-12-01 어두운 금속 부품을 스타푸르트로 잡은 것 36)


def color_matches(color: np.ndarray, box, fruit: str, refs) -> bool:
    """YOLO 상자 가운데 절반의 색(Lab 중앙값)이 fruit 의 기준 색과 가까운가. 기준 색이 없으면 True."""
    import pick_item as P
    if refs is None or fruit not in refs:
        return True
    x0, y0, x1, y1 = box
    cx, cy, hw, hh = (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 4, (y1 - y0) / 4
    r = color[int(max(0, cy - hh)):int(cy + hh) + 1, int(max(0, cx - hw)):int(cx + hw) + 1]
    if r.size == 0:
        return False
    lab = np.median(cv2.cvtColor(r, cv2.COLOR_BGR2LAB).reshape(-1, 3).astype(float), axis=0)
    return dict(P.color_rank(lab, refs)).get(fruit, 1e3) <= YOLO_COLOR_MAX_DIST


WHITE_BG_FRAC = 0.5          # 용과 상자 둘레에서 무채색(채도 45 이하) 픽셀이 이 비율 이상이면 흰 배경 위의 흰 물체로 본다
WHITE_FRUITS = ("dragonfruit",)   # 흰색이라 흰 배경 위의 흰 물체(LIMO 흰 판)와 색으로 구분이 안 되는 재료


def achromatic_ring_fraction(color: np.ndarray, box, k: float = 0.6) -> float:
    """상자 둘레(상자를 가로세로 k 배씩 넓힌 띠)에서 무채색 픽셀 비율. 진짜 용과는 골판지 위라 0.00~0.06, LIMO 흰 판 위 오검출은 0.90 (2026-12-01)."""
    h, w = color.shape[:2]
    x0, y0, x1, y1 = box
    bw, bh = x1 - x0, y1 - y0
    X0, Y0, X1, Y1 = int(max(0, x0 - k * bw)), int(max(0, y0 - k * bh)), int(min(w, x1 + k * bw)), int(min(h, y1 + k * bh))
    m = np.zeros((h, w), bool)
    m[Y0:Y1, X0:X1] = True
    m[int(max(0, y0)):int(y1), int(max(0, x0)):int(x1)] = False
    if not m.any():
        return 0.0
    sat = cv2.cvtColor(color, cv2.COLOR_BGR2HSV)[..., 1][m]
    return float((sat <= K.EMPTY_MAX_SAT).mean())


BOX_NMS_IOU = 0.5            # 서로 다른 이름이어도 상자가 이 이상 겹치면 한 물체로 보고 신뢰도가 높은 것 하나만 남긴다 (한 물체에 라벨이 여러 개 나오는 것 방지)


def _iou(a, b) -> float:
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def dedupe_boxes(boxes):
    """겹치는 YOLO 상자(이름이 달라도)는 신뢰도 높은 것 하나만 남긴다."""
    kept = []
    for b in sorted(boxes, key=lambda t: -t.conf):
        if all(_iou(b.box, k.box) <= BOX_NMS_IOU for k in kept):
            kept.append(b)
    return kept


def dets_from_boxes(boxes, color: np.ndarray = None, refs=None, min_conf: float = 0.4) -> List[dict]:
    """YOLO 상자 → 검출 {"fruit"(영어 ID), "conf", "px"(상자 가운데)}. 이름을 모르거나 신뢰도가 낮거나 색이 안 맞으면(color_matches) 뺀다."""
    if not boxes:
        return []
    from camera_server_path import ensure_camera_server_on_path
    ensure_camera_server_on_path()
    from glr_camera_server.fruit_color import FRUIT_ID
    out = []
    for b in dedupe_boxes(boxes):
        fid = FRUIT_ID.get(b.name)
        if fid is None or b.conf < min_conf:
            continue
        if color is not None and not color_matches(color, b.box, fid, refs):
            continue
        d = {"fruit": fid, "conf": float(b.conf), "px": [(b.box[0] + b.box[2]) / 2, (b.box[1] + b.box[3]) / 2]}
        if color is not None and fid in WHITE_FRUITS:
            d["white_bg"] = achromatic_ring_fraction(color, b.box) >= WHITE_BG_FRAC     # 칸 밖이면 버린다 (merge_dets). 칸 안(흰 칸 바닥)은 그대로
        out.append(d)
    return out


def merge_yolo(entries: List[dict], boxes, min_conf: float = 0.4, color: np.ndarray = None, refs=None) -> List[dict]:
    return merge_dets(entries, dets_from_boxes(boxes, color, refs, min_conf), min_conf)


def merge_dets(entries: List[dict], dets: List[dict], min_conf: float = 0.4) -> List[dict]:
    """YOLO 검출(boxes: .name 한글, .conf, .box)을 칸 항목에 합친다.
    칸 중심 가까이(칸 간격의 YOLO_SLOT_FRAC 안)에 가운데가 있고 신뢰도 YOLO_CLAIM_CONF 이상이면 그 칸의 이름을 YOLO 로 정한다
    (흰 재료는 색으로 비었다고 나오지만 YOLO 가 잡을 수 있다). 그 밖의 검출은 칸 없이 이름표만 따로 낸다.
    entries 가 비어 있으면(박스를 못 찾음) YOLO 검출만 낸다."""
    from workbox_vision import NAMES_KO
    slots = [e for e in entries if e.get("slot")]
    pts = np.array([e["px"] for e in slots], float).reshape(-1, 2)
    spacing = float(np.median(np.linalg.norm(np.diff(pts, axis=0), axis=1))) if len(pts) >= 2 else 0.0
    claimed, out = set(), list(entries)
    for i, d in enumerate(sorted(dets, key=lambda t: -t["conf"])):
        fid, conf = d["fruit"], d["conf"]
        cx, cy = d["px"]
        status = "ok" if conf >= YOLO_OK_CONF else "unsure"
        k = -1
        if len(pts) and spacing > 0 and conf >= YOLO_CLAIM_CONF:
            dist = np.linalg.norm(pts - np.array([cx, cy]), axis=1)
            k = int(np.argmin(dist))
            if dist[k] > YOLO_SLOT_FRAC * spacing or k in claimed:
                k = -1
        if k >= 0:
            claimed.add(k)
            e = slots[k]
            e.update({"fruit": fid, "status": status, "occupied": True, "source": "yolo", "yolo_conf": round(conf, 2),
                      "label": f"{e['slot']}번 {NAMES_KO.get(fid, '?')} {conf:.2f}"})
        elif conf >= max(YOLO_FREE_CONF, min_conf) and not d.get("white_bg"):
            out.append({"id": 1000 + i, "fruit": fid, "status": status, "label": d.get("label") or f"{NAMES_KO.get(fid, '?')} {conf:.2f}",
                        "source": "color" if d.get("held") else "yolo",
                        "yolo_conf": round(conf, 2), "x": None, "y": None, "px": [float(cx), float(cy)], "color_dist": 0.0})
    return out


WINDOW_MM = 80.0            # 초록 띠 둘레 찾는 범위 (띠는 초록 끝벽 위라 박스 원점과 이 안에 있다)
MAX_TAPE_TRIES = 3          # 정해진 범위에서 못 찾았을 때 시험해 볼 초록 덩어리 수 (바닥 매트의 초록 띠가 섞여 있다)
_HINT: list = []            # 마지막으로 박스를 찾은 자리 [(x, y)]. 다음에는 여기를 먼저 본다 (박스가 정해진 범위 밖에 놓였을 때)


def _accepted(fit) -> bool:
    return fit.score <= MAX_SCORE_PX and fit.tape_uv is not None


REFINE_ABOVE_PX = 6.5       # 맞춤 점수가 이보다 나쁘면 테두리 높이도 바꿔 가며 다시 맞춘다
                            # 2026-12-03: 5.0 이었을 때 scan_kitbox_r 에서 점수 5.0 인 프레임이 60 mm 를 골라(4.5 px) 1번 칸 끝이 초록 선에서 떨어졌다.
                            # scan_kitbox_r 사진(12-02, 12-03, 재료 든 박스 포함)은 3.6~5.9. 팀원 자세(12-01)는 80 mm 에서 8.5 라 여전히 다시 맞춘다.
RIM_MIN_GAIN_PX = 1.0       # 다른 높이는 점수가 이만큼 이상 좋아질 때만 쓴다 (60 mm 를 고른 것은 0.5 px 차이였다)
PLAUSIBLE_PX = 14.0         # 초록 띠가 있고 점수가 이 안이면 박스를 거의 맞춘 것으로 보고 높이를 찾아 본다
RIM_COARSE_MM = (20.0, -20.0)
RIM_FINE_MM = (10.0, -10.0)
_RIM: list = []             # 마지막으로 잘 맞은 테두리 높이 [mm]. 다음 프레임은 이 높이로 먼저 맞춘다


def find_slots_anywhere(color: np.ndarray, cam, rim_z: float):
    """박스 위치와 테두리 높이를 찾는다. 높이는 rim_z(또는 지난번에 잘 맞은 값)에서 시작해, 점수가 나쁘면 위아래로 바꿔 가며 가장 잘 맞는 값을 쓴다.
    2026-12-01 로봇 반대편 자세에서는 80 mm 로 점수 8.5, 100 mm 로 3.8 이었다 (80 은 scan_kitbox_r 사진에서 정한 임시값이라 자세마다 어긋날 수 있다)."""
    z0 = _RIM[0] if _RIM else rim_z
    best = _find_at_height(color, cam, z0)

    first = best.score

    def better(f) -> bool:
        return f.tape_uv is not None and f.score < best.score and f.score <= first - RIM_MIN_GAIN_PX

    if best.tape_uv is not None and REFINE_ABOVE_PX < best.score <= PLAUSIBLE_PX:
        for dz in RIM_COARSE_MM:                          # 위아래 20 mm
            f = _find_at_height(color, cam, z0 + dz)
            if better(f):
                best = f
        z1 = best.rim_z
        for dz in (RIM_FINE_MM if best.score > REFINE_ABOVE_PX else ()):      # 20 mm 단계에서 이미 충분히 맞으면(5 px 이하) 생략
            f = _find_at_height(color, cam, z1 + dz)  # 이긴 쪽 둘레 10 mm
            if better(f):
                best = f
    if _accepted(best):
        _RIM[:] = [best.rim_z]
    return best


def _find_at_height(color: np.ndarray, cam, rim_z: float):
    """박스 위치를 정해진 범위(kitbox_slots.SEARCH_X, Y: LIMO 키팅 자리)에서 먼저 찾고, 안 되면 초록 띠 둘레에서 다시 찾는다.
    LIMO 가 놓이는 자리가 바뀌면(2026-12-01 로봇 반대편 x -434 쪽) 정해진 범위에는 박스가 없다. kitbox_slots 는 고치지 않고 그 범위 상수를 이 호출 동안만 바꾼다."""
    windows = [None]                                                   # None = 정해진 범위
    if _HINT:
        windows.insert(0, _HINT[0])
    for uv in K.green_tape_candidates(color)[:MAX_TAPE_TRIES]:
        x, y = cam.point_at_z(uv[0], uv[1], rim_z)[:2]
        windows.append((float(x), float(y)))
    old = (K.SEARCH_X, K.SEARCH_Y)
    best = None
    try:
        for w in windows:
            if w is not None:
                K.SEARCH_X, K.SEARCH_Y = (w[0] - WINDOW_MM, w[0] + WINDOW_MM), (w[1] - WINDOW_MM, w[1] + WINDOW_MM)
            fit = K.find_slots(color, cam, rim_z)
            if best is None or fit.score < best.score:
                best = fit
            if _accepted(fit):
                best = fit
                break
            K.SEARCH_X, K.SEARCH_Y = old
    finally:
        K.SEARCH_X, K.SEARCH_Y = old
    if _accepted(best):
        _HINT[:] = [(best.x, best.y)]
    return best


FIT_REFRESH_S = 5.0         # 박스 맞춤(약 1.5 초, 첫 프레임은 높이를 찾느라 약 8 초)을 이 간격으로만 다시 한다. 그 사이에는 지난 맞춤으로 칸 판정만 한다
FIT_MAX_STALE_S = 20.0      # 다시 맞춘 결과가 이 시간 넘게 안 오면(박스를 못 찾는 중) 지난 맞춤을 버린다
_CACHE: dict = {"fit": None, "key": None, "t": 0.0, "busy": False, "found_t": 0.0, "token": None, "stamp": 0, "gen": 0}


def reset_fit_cache() -> None:
    """지난 박스 맞춤을 버린다. 도는 중인 백그라운드 맞춤의 결과도 받지 않는다 (gen 이 바뀜).
    2026-12-03: 팔이 움직이는 동안 찍힌 화면으로 맞춘 엉뚱한 칸이 캐시에 남아, 모드를 바꿔도 다시 쓰였다 (arm_watch.py)."""
    _CACHE.update(fit=None, key=None, t=0.0, found_t=0.0, token=None, gen=_CACHE["gen"] + 1)
    _RIM.clear()                                  # 엉뚱한 맞춤이 남긴 테두리 높이도 버린다 (다음 맞춤은 기본 높이부터)


def cached_fit(color: np.ndarray, cam, rim_z: float, key, background: bool = True):
    e = cached_fit_entry(color, cam, rim_z, key, background)
    return e["fit"] if e else None


def cached_fit_entry(color: np.ndarray, cam, rim_z: float, key, background: bool = True, token=None):
    """박스 맞춤을 캐시해서 돌려준다 (없으면 None). 오래되면 백그라운드 스레드에서 새로 맞추고 그동안은 지난 것을 쓴다.
    인식 1 회가 1.5 초 걸려 화면 반영이 느리던 것을 줄이기 위해서다 (YOLO 0.01 초, 칸 판정 0.00 초, 박스 맞춤 1.49 초). background=False 면 그 자리에서 맞춘다."""
    import threading
    import time
    now = time.monotonic()
    if not background:
        fit = find_slots_anywhere(color, cam, rim_z)
        return {"fit": fit, "token": token, "stamp": 0} if _accepted(fit) else None
    if _CACHE["key"] != key:
        _CACHE.update(fit=None, key=key, t=0.0, found_t=0.0)
    age = now - _CACHE["t"]
    if _CACHE["fit"] is not None and now - _CACHE["found_t"] > FIT_MAX_STALE_S:
        _CACHE.update(fit=None)
    if not _CACHE.get("stop") and not _CACHE["busy"] and (_CACHE["fit"] is None or age > FIT_REFRESH_S):
        _CACHE["busy"] = True
        frame = color.copy()
        frame_token = token
        gen = _CACHE["gen"]

        def refit():
            try:
                fit = find_slots_anywhere(frame, cam, rim_z)
                t = time.monotonic()
                if gen != _CACHE["gen"]:
                    return                          # 도는 동안 reset_fit_cache 가 불렸다: 이 화면은 이미 믿지 않는다
                if _accepted(fit):
                    _CACHE.update(fit=fit, t=t, found_t=t, token=frame_token, stamp=_CACHE["stamp"] + 1)
                else:
                    _CACHE.update(t=t)              # 못 찾았다: 지난 맞춤은 FIT_MAX_STALE_S 까지만 쓴다
            finally:
                _CACHE["busy"] = False
        threading.Thread(target=refit, daemon=True).start()
    if _CACHE["fit"] is None:
        return None
    return {"fit": _CACHE["fit"], "token": _CACHE["token"], "stamp": _CACHE["stamp"]}


def shutdown(timeout_s: float = 15.0) -> None:
    """백그라운드 박스 맞춤이 끝나길 기다린다. 도는 중에 프로그램이 끝나면 'terminate called without an active exception' 으로 죽는다."""
    import time
    _CACHE["stop"] = True
    t0 = time.monotonic()
    while _CACHE["busy"] and time.monotonic() - t0 < timeout_s:
        time.sleep(0.05)


def analyze_kitbox(color: np.ndarray, pose: str = POSE, rim_z: float = K.RIM_Z_DEFAULT, tcp=None, detector=None,
                   background: bool = False) -> Tuple[List[dict], dict, str]:
    """(칸 항목 목록, 요약, 메모). tcp = (xyz, rpy) 를 주면 pose 이름 대신 그 자세로 계산한다. detector(YoloDetector)를 주면 YOLO 검출을 합친다. background=True 면 박스 맞춤을 캐시하고 백그라운드로 갱신한다(라이브 화면용). color 는 1920x1080 BGR. 키트박스를 못 찾으면 ([], {}, 이유).
    항목은 live_workbox 의 따라가기가 쓰는 형태 ("px", "status", "x", "y", "fruit") + "label"(그릴 글자), "slot"(번호)."""
    import find_items as F
    import box_correct as B
    from handeye import HandEye
    from settings import VisionSettings
    from taught_poses import TaughtPoses
    st = VisionSettings.from_env()
    xyz, rpy = tcp if tcp is not None else TaughtPoses(st.pose_file).tcp(pose)
    cam = B.CameraPose.from_handeye(HandEye.load(st.handeye_path, width=color.shape[1]), np.asarray(xyz, float), np.asarray(rpy, float))
    import find_items as F0
    refs = F0.load_refs()
    boxes = detector.detect(color) if detector is not None else []
    fit = cached_fit(color, cam, rim_z, (tuple(xyz), tuple(rpy), color.shape), background)
    if fit is None:
        return merge_yolo([], boxes, color=color, refs=refs), {}, "초록 띠·맞춤 점수"
    import dataclasses
    fit = dataclasses.replace(fit)                  # 칸 판정이 fit 을 고치므로 캐시를 복사해서 쓴다
    K.judge_slots(color, cam, fit)
    refs = F.load_refs()
    lab = cv2.cvtColor(color, cv2.COLOR_BGR2LAB).astype(float)
    hsv = cv2.cvtColor(color, cv2.COLOR_BGR2HSV)
    from workbox_vision import NAMES_KO
    entries = []
    for k, (x, y) in enumerate(fit.slots):
        uv, c = slot_inner_pixels(cam, fit, k, color.shape)
        if not np.isfinite(c).all():
            continue
        occ = fit.occupied[k]
        name, status, dist = "", "ok", 0.0
        if occ is None:
            label, status = f"{k + 1}번 모름", "unsure"
        elif not occ:
            label = f"{k + 1}번 비어 있음"
        else:
            name, status, dist = name_slot_item(lab, hsv, uv, refs)
            label = f"{k + 1}번 {NAMES_KO.get(name, '?')}"
        entries.append({"id": k + 1, "slot": k + 1, "fruit": name, "status": status, "label": label, "occupied": occ,
                        "x": round(float(x), 1), "y": round(float(y), 1), "px": [float(c[0]), float(c[1])], "color_dist": round(dist, 1)})
    pts = fit.to_world(K.MODEL[:, 0], K.MODEL[:, 1])
    ol = K._project(cam, np.column_stack([pts, np.full(len(pts), fit.rim_z)]))
    outline = [[round(float(u), 1), round(float(v), 1)] for u, v in ol[np.isfinite(ol).all(1)]]
    summary = {**fit.summary(), "outline": outline}
    return merge_yolo(entries, boxes, color=color, refs=refs), summary, ""


# ================================================================ 라이브 화면 (영상만으로 따라가기)
# 2026-12-01 사용자: 팔·그리퍼를 돌리면 박스 선과 객체 인식이 느리게 따라오고, 재료가 아닌 곳에 칸이 그려진다.
# 원인: 박스 맞춤이 --tcp(고정 값)로 계산하는데 팔이 움직이면 그 값이 틀려서, 새로 맞춘 박스가 엉뚱한 곳에 놓인다 (지금은 실시간 TCP 가 없다).
# 그래서 칸 중심과 빨간 선 점을 영상 흐름(Tracker)으로 프레임마다 따라가고, 새로 맞춘 박스는 지금 따라가는 것과 겹칠 때만 받는다.
BOX_AGREE_FRAC = 0.5        # 새 맞춤의 칸 중심이 따라가는 칸 중심과 칸 간격의 이 비율 안으로 평균 겹쳐야 받는다
BOX_MIN_SLOTS = 3           # 보이는 칸이 이보다 적으면 박스를 잃은 것으로 보고 새 맞춤을 그대로 받는다
OUTLINE_STEP = 2            # 빨간 선 점을 이 간격으로 솎아 따라간다
DET_HOLD_S = 1.2            # YOLO 가 한두 번 놓쳐도 이 시간 동안은 마지막 검출을 따라가며 보여 준다 (깜빡임 방지)
DET_MATCH_PX = 120.0        # 같은 재료의 새 검출이 이 거리(1080p) 안이면 같은 것으로 본다
DET_SHOW_HITS = 2           # 처음 나타난 검출은 이 횟수 이상 연속으로 확인돼야 보인다 (신뢰도가 높으면 바로)
DET_SHOW_CONF = 0.85        # 이 이상이면 한 번만 잡혀도 바로 보인다
DISC_FRAC = 0.28            # 칸 안 재료 판정 원 반지름 = 칸 간격 x 이 값
_REFS: list = []


def _refs():
    if not _REFS:
        import find_items as F0
        _REFS.append(F0.load_refs())
    return _REFS[0]


def fit_geometry(frame: np.ndarray, pose: str, tcp, rim_z: float = K.RIM_Z_DEFAULT, token=None):
    """박스 맞춤(캐시, 백그라운드 갱신)을 화면 좌표의 칸 중심 5개와 빨간 선 점으로 바꾼다. 아직 못 찾았으면 None.
    돌려주는 것: {"slots": [{"slot","x","y","px"}], "outline": [[u, v]], "summary", "src"(맞춘 영상 토큰), "stamp"(새 맞춤마다 1씩 커짐)}"""
    import box_correct as B
    from handeye import HandEye
    from settings import VisionSettings
    from taught_poses import TaughtPoses
    st = VisionSettings.from_env()
    xyz, rpy = tcp if tcp is not None else TaughtPoses(st.pose_file).tcp(pose)
    cam = B.CameraPose.from_handeye(HandEye.load(st.handeye_path, width=frame.shape[1]), np.asarray(xyz, float), np.asarray(rpy, float))
    ent = cached_fit_entry(frame, cam, rim_z, (tuple(xyz), tuple(rpy), frame.shape), True, token)
    if ent is None:
        return None
    fit = ent["fit"]
    slots = []
    for k, (x, y) in enumerate(fit.slots):
        c = K._project(cam, np.array([[x, y, fit.rim_z]]))[0]
        if np.isfinite(c).all():
            slots.append({"slot": k + 1, "id": k + 1, "x": round(float(x), 1), "y": round(float(y), 1), "px": [float(c[0]), float(c[1])]})
    pts = fit.to_world(K.MODEL[:, 0], K.MODEL[:, 1])
    ol = K._project(cam, np.column_stack([pts, np.full(len(pts), fit.rim_z)]))
    outline = [[float(u), float(v)] for u, v in ol[np.isfinite(ol).all(1)][::OUTLINE_STEP]]
    return {"slots": slots, "outline": outline, "summary": fit.summary(), "src": ent["token"], "stamp": ent["stamp"]}


# 손가락 사이(쥔 재료) 인식: YOLO 는 가까이서 쥔 모습을 못 본다 (딸기 0.15). 쥔 재료는 늘 두 손가락 사이 같은 자리에 오므로 그 자리의 색으로 이름을 붙인다.
HELD_PATCH = (820, 520, 1000, 700)   # 1080p 기준 가운데 칸 (x0, y0, x1, y1). 2026-12-01 딸기·키위·연두 재료를 쥔 화면 3장에서 정했다
HELD_MIN_FRAC = 0.6                  # 이 칸에서 재료 색(채도 45 초과, 밝기 80 이상) 픽셀이 이 비율 이상이어야 쥔 것으로 본다 (어두운 금속 부품 0.33)
HELD_MIN_AREA = 30000                # 그 칸을 지나는 재료 색 덩어리의 최소 넓이 (1080p 픽셀)
HELD_MAX_DIST = 9.0                  # 기준 색과 이 안이면 ok (find_items.MAX_COLOR_DIST), 16 이하면 unsure (pick_item.UNSURE_MAX_DIST)
HELD_UNSURE_DIST = 16.0
HELD_MIN_MARGIN = 2.0                # 2등과의 거리 차가 이보다 작으면 이름을 붙이지 않는다 (스타푸르트 11.4 / 키위 12.0)
HELD_SKIP_YOLO_PX = 250.0            # 이 안에 YOLO 검출(신뢰도 0.5 이상)이 이미 있으면 YOLO 를 믿는다


def held_det(frame1080: np.ndarray, refs):
    """손가락 사이 재료의 검출 {"fruit","conf","px","label","held"} 또는 None. 색만 본다 (칸 번호·좌표 없음)."""
    import pick_item as P
    from workbox_vision import NAMES_KO
    x0, y0, x1, y1 = HELD_PATCH
    hsv = cv2.cvtColor(frame1080, cv2.COLOR_BGR2HSV)
    m = ((hsv[..., 1] > K.EMPTY_MAX_SAT) & (hsv[..., 2] >= K.ITEM_MIN_VAL)).astype(np.uint8)
    if m[y0:y1, x0:x1].mean() < HELD_MIN_FRAC:
        return None
    n, lab_, st, _ = cv2.connectedComponentsWithStats(cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((9, 9), np.uint8)))
    c = lab_[(y0 + y1) // 2, (x0 + x1) // 2]
    if c == 0 or st[c, cv2.CC_STAT_AREA] < HELD_MIN_AREA:
        return None
    ys, xs = np.nonzero(lab_ == c)
    lab = np.median(cv2.cvtColor(frame1080, cv2.COLOR_BGR2LAB)[ys, xs].astype(float), axis=0)
    rank = P.color_rank(lab, refs)
    (name, d1), d2 = rank[0], rank[1][1]
    if d1 > HELD_UNSURE_DIST or d2 - d1 < HELD_MIN_MARGIN:
        return None
    ok = d1 <= HELD_MAX_DIST and d2 - d1 >= 4.0
    return {"fruit": name, "conf": 0.9 if ok else 0.75, "px": [float(xs.mean()), float(ys.mean())], "held": True,
            "label": f"{NAMES_KO.get(name, '?')} (색{'' if ok else '?'})", "color_dist": round(d1, 1)}


def kitbox_work(frame: np.ndarray, pose: str, tcp, detector, token) -> Tuple[List[dict], dict, str]:
    """라이브 인식 한 번: (YOLO 검출 목록, {"geom": 박스 맞춤 또는 None}, 메모). 가볍다 (YOLO 0.01 초, 박스 맞춤은 캐시)."""
    boxes = detector.detect(frame) if detector is not None else []
    dets = dets_from_boxes(boxes, frame, _refs())
    h = held_det(frame if frame.shape[1] == 1920 else cv2.resize(frame, (1920, 1080)), _refs())
    cx, cy = (HELD_PATCH[0] + HELD_PATCH[2]) / 2, (HELD_PATCH[1] + HELD_PATCH[3]) / 2
    if h is not None and not any(d["conf"] >= YOLO_CLAIM_CONF and np.hypot(d["px"][0] - cx, d["px"][1] - cy) < HELD_SKIP_YOLO_PX for d in dets):
        dets.append(h)
    geom = fit_geometry(frame, pose, tcp, token=token)
    return dets, {"geom": geom}, "" if geom else "초록 띠·맞춤 점수"


def slot_entries_state(slots: List[dict], frame: np.ndarray, refs) -> List[dict]:
    """따라가는 칸 중심(px, 1920 기준) 둘레 원 안의 색으로 칸마다 비어 있음/재료 이름/모름을 정한다 (칸 번호 순). frame 은 카메라 원본(크기 무관)."""
    if not slots:
        return []
    slots = sorted(slots, key=lambda e: e["slot"])
    pts = np.array([e["px"] for e in slots], float)
    spacing = float(np.median(np.linalg.norm(np.diff(pts, axis=0), axis=1))) if len(pts) >= 2 else 80.0
    r = max(6.0, spacing * DISC_FRAC)
    sc = frame.shape[1] / 1920.0
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    lab = cv2.cvtColor(frame, cv2.COLOR_BGR2LAB).astype(float)
    from workbox_vision import NAMES_KO
    h, w = frame.shape[:2]
    out = []
    for e in slots:
        cx, cy = e["px"][0] * sc, e["px"][1] * sc
        rr = r * sc
        uu, vv = np.meshgrid(np.arange(int(cx - rr), int(cx + rr) + 1), np.arange(int(cy - rr), int(cy + rr) + 1))
        m = ((uu - cx) ** 2 + (vv - cy) ** 2 <= rr * rr) & (uu >= 0) & (uu < w) & (vv >= 0) & (vv < h)
        d = dict(e)
        d.update({"fruit": "", "status": "ok", "occupied": False, "source": "color"})
        if m.mean() < 0.5 or m.sum() < 20:
            d.update({"occupied": None, "status": "unsure", "label": f"{e['slot']}번 모름"})
        else:
            uv = np.column_stack([uu[m], vv[m]]).astype(float)
            px = hsv[uv[:, 1].astype(int), uv[:, 0].astype(int)].astype(float)
            colored = ((px[:, 1] > K.EMPTY_MAX_SAT) & (px[:, 2] >= K.ITEM_MIN_VAL)).mean()
            dark = ((px[:, 1] <= K.EMPTY_MAX_SAT) & (px[:, 2] < K.OCCLUDED_MAX_VAL)).mean()
            if colored >= K.OCCUPIED_MIN_FRAC:
                name, status, dist = name_slot_item(lab, hsv, uv, refs)
                d.update({"occupied": True, "fruit": name, "status": status, "color_dist": round(dist, 1),
                          "label": f"{e['slot']}번 {NAMES_KO.get(name, '?')}"})
            elif dark >= K.OCCLUDED_MIN_FRAC:
                d.update({"occupied": None, "status": "unsure", "label": f"{e['slot']}번 모름"})
            else:
                d["label"] = f"{e['slot']}번 비어 있음"
        out.append(d)
    return out


IMG_W, IMG_H = 1920, 1080   # 칸·선의 화면 좌표 기준 (1080p)
POSE_MIN_POINTS = 8         # 박스를 따라가려면 따라가는 점이 이 개수 이상 남아 있어야 한다
POSE_MIN_INLIER_FRAC = 0.5  # 그중 하나의 평면 변환에 맞는 점이 이 비율 이상이어야 한다
POSE_RANSAC_PX = 6.0        # 변환에 맞는 점의 허용 오차 (1080p 픽셀)
POSE_MAX_RMS_PX = 6.0       # 맞는 점들의 변환 오차 평균제곱근이 이보다 크면 따라가기를 믿지 않는다
POSE_SCALE_RANGE = (0.3, 3.5)   # 박스 선이 처음 맞춘 크기의 이 배율 밖으로 변하면(터무니없는 변환) 숨긴다
# 팔이 그 자세에 있다고 실제 TCP 로 확인되면 TCP 가 틀렸을 걱정이 없으므로 MAX_SCORE_PX(10)까지 받는다.
# 2026-12-03: 칸 3개에 재료가 든 박스는 바른 자리도 9.35 px 였다 (초록 선은 끝벽 위).
RESTORED_REPLACE_AFTER = 3   # 기억한 박스를 쓰는 중에, 겹치지 않는 잘 맞은 맞춤이 이만큼 이어지면 그것으로 바꾼다
ADOPT_MAX_SCORE_PX = 6.0    # 새 박스 맞춤은 점수가 이 이하일 때만 받는다 (잘 맞으면 3.5~4.7, TCP 가 틀렸을 때 6.5 이상)


class BoxTrack:
    """키트박스 한 번의 맞춤(칸 중심 5개 + 빨간 선 점)과 그것을 영상에서 따라가는 상태.
    점을 하나씩 따라가면 서로 다른 곳으로 흩어져 선이 무너진다(2026-12-01 그리퍼를 돌릴 때). 그래서 따라간 점들로 박스 전체의 평면 변환(호모그래피)을
    구하고, 처음 맞춘 칸·선을 그 변환으로 옮겨 그린다. 박스 모양이 유지되고, 변환을 믿을 수 없거나 박스 전체가 화면 안에 없으면 보이지 않는다."""

    def __init__(self, tracker_cls) -> None:
        self.tr = tracker_cls()
        self.meta: List[dict] = []
        self.ref_outline = np.zeros((0, 2))
        self._memo = (None, None)

    def reset(self, src_token, geom: dict, frames=None) -> None:
        if frames is not None:
            self.tr.frames = list(frames)
        entries = [dict(e, ref=list(e["px"])) for e in geom["slots"]]
        entries += [{"dot": True, "id": -1 - i, "px": list(p), "ref": list(p), "status": "ok"} for i, p in enumerate(geom["outline"])]
        self.tr.reset(src_token, entries)
        self.meta = [dict({k: v for k, v in e.items() if k not in ("px", "ref")}, ref=list(e["px"])) for e in geom["slots"]]
        self.ref_outline = np.array(geom["outline"], float).reshape(-1, 2)
        self._memo = (None, None)

    def pose(self):
        """처음 맞춘 화면 → 지금 화면의 평면 변환(3x3). 믿을 수 없으면 None."""
        key = id(self.tr.frames[-1][0]) if self.tr.frames else None
        if self._memo[0] == key and key is not None:
            return self._memo[1]
        H = self._pose()
        self._memo = (key, H)
        return H

    def _pose(self):
        ents = [e for e in self.tr.entries if "ref" in e]
        if len(ents) < POSE_MIN_POINTS or len(self.ref_outline) < 3:
            return None
        src = np.array([e["ref"] for e in ents], np.float32)
        dst = np.array([e["px"] for e in ents], np.float32)
        H, mask = cv2.findHomography(src, dst, cv2.RANSAC, POSE_RANSAC_PX)
        if H is None or mask is None:
            return None
        inl = mask.ravel().astype(bool)
        if inl.sum() < POSE_MIN_POINTS or inl.sum() < POSE_MIN_INLIER_FRAC * len(ents):
            return None
        proj = cv2.perspectiveTransform(src[inl].reshape(-1, 1, 2), H).reshape(-1, 2)
        if float(np.sqrt(np.mean(np.sum((proj - dst[inl]) ** 2, axis=1)))) > POSE_MAX_RMS_PX:
            return None
        o = cv2.perspectiveTransform(self.ref_outline.astype(np.float32).reshape(-1, 1, 2), H).reshape(-1, 2)
        if not np.isfinite(o).all() or (o[:, 0] < 0).any() or (o[:, 0] > IMG_W).any() or (o[:, 1] < 0).any() or (o[:, 1] > IMG_H).any():
            return None                                       # 박스 전체가 화면 안에 보이지 않는다: 숨긴다
        ref_area = np.ptp(self.ref_outline[:, 0]) * np.ptp(self.ref_outline[:, 1])
        area = np.ptp(o[:, 0]) * np.ptp(o[:, 1])
        if ref_area <= 0 or not (POSE_SCALE_RANGE[0] <= area / ref_area <= POSE_SCALE_RANGE[1]):
            return None
        return H

    def _apply(self, H, pts: np.ndarray) -> np.ndarray:
        return cv2.perspectiveTransform(np.asarray(pts, np.float32).reshape(-1, 1, 2), H).reshape(-1, 2)

    def slots(self) -> List[dict]:
        H = self.pose()
        if H is None or not self.meta:
            return []
        px = self._apply(H, np.array([m["ref"] for m in self.meta]))
        return [dict({k: v for k, v in m.items() if k != "ref"}, px=[float(u), float(v)]) for m, (u, v) in zip(self.meta, px)]

    def outline(self) -> List[dict]:
        H = self.pose()
        if H is None:
            return []
        return [{"dot": True, "id": -1 - i, "px": [float(u), float(v)], "status": "ok"} for i, (u, v) in enumerate(self._apply(H, self.ref_outline))]


class KitboxLive:
    """키트박스 라이브 화면의 상태. 박스(칸 중심·빨간 선)는 BoxTrack 으로 하나의 평면 변환으로 따라가고, YOLO 검출(dets)은 점마다 영상 흐름으로 따라간다.
    화면에 낼 때마다 따라간 위치로 칸 상태·이름을 새로 정한다. tracker_cls 는 live_workbox.Tracker (순환 import 를 피해 받는다)."""

    def __init__(self, tracker_cls) -> None:
        self._cls = tracker_cls
        self.box = BoxTrack(tracker_cls)
        self.dets = tracker_cls()
        self.note, self.last_stamp, self.rejected = "", 0, 0
        # 2026-12-03 사용자 결정: 칸에 재료가 들어가면 경계선이 가려져 바른 맞춤도 점수가 9 px 넘게 나온다(받는 기준 6 px).
        # 그래서 마지막으로 잘 맞은 박스를 기억해 두고(good), 팔이 같은 자세로 돌아오면 그대로 다시 그린다(restore).
        # 같은 TCP(3 mm 안)면 화면 속 박스 자리도 같다.
        self.good = None          # 마지막으로 받은 맞춤 (geom)
        self.restored = False     # 지금 박스가 기억한 맞춤이다 (새로 잘 맞은 맞춤이 오면 False)
        self._pending = None
        self.arm_at = False       # 팔이 칸을 계산하는 자세에 있다고 실제 TCP 로 확인됨 (live_workbox 가 정한다)

    def add_frame(self, token, gray: np.ndarray) -> None:
        self.box.tr.add_frame(token, gray)
        self.dets.add_frame(token, gray)
        if self._pending is not None:                           # 기억한 박스를 이 프레임의 박스로 놓는다
            geom, self._pending = self._pending, None
            self.box.reset(token, geom)
            self.good, self.restored = geom, True

    def restore(self, geom) -> None:
        """팔이 칸을 계산하는 자세로 돌아왔을 때: 그 자세에서 마지막으로 잘 맞은 박스를 다음 프레임부터 다시 그린다."""
        self._pending = geom

    def _slots(self) -> List[dict]:
        return self.box.slots()

    def _smooth(self, dets: List[dict], now: float) -> List[dict]:
        """새 검출을 이전 검출과 이어 붙인다 (같은 재료·가까운 자리). 이어지면 확인 횟수(hits)를 올리고, 이번에 안 잡힌 이전 검출은
        DET_HOLD_S 동안 따라가던 자리 그대로 둔다. YOLO 가 프레임마다 잡았다 놓았다 해도 화면이 깜빡이지 않게 한다."""
        old = [dict(e) for e in self.dets.entries]
        out, used = [], set()
        for d in sorted(dets, key=lambda t: -t["conf"]):
            best, bd = None, DET_MATCH_PX
            for i, o in enumerate(old):
                if i in used or o["fruit"] != d["fruit"]:
                    continue
                dist = float(np.hypot(o["px"][0] - d["px"][0], o["px"][1] - d["px"][1]))
                if dist < bd:
                    best, bd = i, dist
            nd = dict(d, hits=1, last=now)
            if best is not None:
                used.add(best)
                nd["hits"] = old[best].get("hits", 1) + 1
            out.append(nd)
        for i, o in enumerate(old):
            if i not in used and now - o.get("last", 0.0) <= DET_HOLD_S:
                out.append(o)                                   # 이번에 못 봤지만 아직 유지 (따라가던 자리 그대로)
        return out

    def on_result(self, res, now: float = None) -> None:
        """res = (YOLO 검출, {"geom"}, 메모, 프레임, 인식한 영상). 검출은 이어 붙여 깜빡임을 줄이고, 새 박스 맞춤은 겹칠 때만 받는다."""
        import time
        dets, extra, note, _, src = res
        self.dets.reset(src, self._smooth(dets, time.monotonic() if now is None else now))
        self.note = note
        geom = extra.get("geom")
        if geom is None or geom["stamp"] == self.last_stamp:
            return
        self.last_stamp = geom["stamp"]
        limit = MAX_SCORE_PX if self.arm_at else ADOPT_MAX_SCORE_PX
        if geom["summary"].get("score_px", 0.0) > limit:
            return                                              # 잘 안 맞은 맞춤: TCP 가 지금 팔 위치와 다를 때 나온다. 받지 않는다
        cand = BoxTrack(self._cls)                              # 새 맞춤을 그 영상 프레임부터 지금까지 따라잡혀 놓고 비교한다
        cand.reset(geom["src"], geom, frames=self.box.tr.frames)
        have = self._slots()
        if len(have) < BOX_MIN_SLOTS:
            self._adopt(cand, geom)                             # 지금 보이는 박스가 없다: 새 맞춤을 그대로 받는다
            return
        new = {e["slot"]: e["px"] for e in cand.slots()}
        pairs = [(e["px"], new[e["slot"]]) for e in have if e["slot"] in new]
        pts = np.array([e["px"] for e in have], float)
        spacing = float(np.median(np.linalg.norm(np.diff(pts, axis=0), axis=1))) if len(pts) >= 2 else 80.0
        if pairs and float(np.mean([np.hypot(a[0] - b[0], a[1] - b[1]) for a, b in pairs])) <= BOX_AGREE_FRAC * spacing:
            self._adopt(cand, geom)                             # 겹친다: 따라가며 쌓인 오차를 새 맞춤으로 바로잡는다
        else:
            self.rejected += 1                                  # 겹치지 않는다: TCP 가 틀려진 뒤의 가짜 박스. 따라가는 것을 믿는다
            if self.restored and self.rejected >= RESTORED_REPLACE_AFTER:
                self._adopt(cand, geom)                         # 기억한 박스와 잘 맞은 새 맞춤이 계속 다르다: 박스(LIMO)가 옮겨졌다

    def _adopt(self, cand, geom) -> None:
        self.box, self.good, self.restored, self.rejected = cand, geom, False, 0

    def entries(self, frame: np.ndarray) -> List[dict]:
        """지금 화면에 낼 항목: 칸(이름·상태), 칸 밖 YOLO 검출, 빨간 선 점. 박스를 믿을 수 없거나 전체가 안 보이면 칸·선은 없다."""
        slots = self._slots()
        base = slot_entries_state(slots, frame, _refs()) if len(slots) >= BOX_MIN_SLOTS else []
        visible = [dict(d) for d in self.dets.entries if d.get("hits", 1) >= DET_SHOW_HITS or d["conf"] >= DET_SHOW_CONF]
        shown = merge_dets(base, visible)
        return shown + self.box.outline() if base else shown

    def header(self, where: str, yolo_on: bool, shown: List[dict]) -> str:
        """화면 제목. 주제(자세, 키트박스, 재료, 인식 방식)를 ' │ ' 로 나누고, 못 찾은 이유는 키트박스 항목 안에 둔다."""
        n_slot = sum(1 for e in shown if e.get("slot"))
        n_free = sum(1 for e in shown if not e.get("slot") and not e.get("dot"))
        box = "키트박스: " + (f"칸 {n_slot}개" if n_slot else "못 찾음")
        if self.restored and n_slot:
            box += " (이전 맞춤)"                      # 재료가 들어가 새 맞춤이 기준을 못 넘는 동안, 같은 자세에서 잘 맞았던 박스를 그린다
        elif self.rejected >= 3 and n_slot:
            box += " (새 맞춤이 안 겹침: TCP 확인)"
        elif self.note and not n_slot:
            box += f" ({self.note})"                   # 못 찾은 이유 (초록 띠·맞춤 점수 등)는 키트박스 항목 안에 둔다
        parts = [where, box, f"재료(칸 밖): {n_free}개" if n_free else "재료(칸 밖): 없음"]
        if yolo_on:
            parts.append("YOLO")
        return " │ ".join(parts)
