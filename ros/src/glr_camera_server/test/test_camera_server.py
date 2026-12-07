"""카메라 서버 핵심 로직 시험 (ROS·카메라 없이, 합성 영상)."""
import json
import time
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from glr_camera_server.fruit_color import default_config
from glr_camera_server.frames import LatestFrames, image_to_bgr, image_to_depth_mm
from glr_camera_server.geometry import Intrinsics, TcpInCamera
from glr_camera_server.pipeline import PerceptionPipeline

K848 = Intrinsics(600.0, 600.0, 424.0, 240.0, 848)
FRUIT_COLOR_REF = default_config().refs      # 기준 색은 config/fruit_colors.yaml 이 단일 출처


def test_intrinsics_point_and_scaling():
    p = K848.point(424, 240, 400)                 # 광축 위: x, y 는 0, z 는 깊이(m)
    assert p == pytest.approx([0.0, 0.0, 0.4])
    p = K848.point(424 + 60, 240 - 30, 500)       # 오른쪽·위쪽: x +, y -
    assert p == pytest.approx([0.05, -0.025, 0.5])
    half = K848.scaled(424)                       # 영상을 절반으로 줄이면 같은 점이 같은 3D 가 된다
    assert half.point(212 + 30, 120 - 15, 500) == pytest.approx(p)


def test_tcp_in_camera(tmp_path):
    f = tmp_path / 'handeye.json'                 # 카메라가 TCP 에서 -z 로 100 mm, 회전 없음
    f.write_text(json.dumps({'R_tc': np.eye(3).tolist(), 't_c': [0, 0, -100.0]}))
    tcp = TcpInCamera.from_handeye(f)
    assert tcp.available and tcp.p == pytest.approx([0, 0, 0.1])    # 카메라 축으로 본 TCP 는 앞 100 mm
    assert tcp.relative(np.array([0.0, 0.0, 0.3])) == pytest.approx([0, 0, 0.2])
    none = TcpInCamera.from_handeye(tmp_path / 'missing.json')      # 보정 파일이 없으면 카메라 원점 기준 그대로
    assert not none.available and none.relative(np.array([1.0, 2.0, 3.0])) == pytest.approx([1, 2, 3])


def test_image_conversion_handles_stride_and_encoding():
    h, w = 4, 6
    rgb = np.arange(h * w * 3, dtype=np.uint8).reshape(h, w, 3)
    padded = np.zeros((h, w * 3 + 4), np.uint8)   # step 이 폭보다 큰 경우
    padded[:, :w * 3] = rgb.reshape(h, w * 3)
    msg = SimpleNamespace(encoding='rgb8', height=h, width=w, step=w * 3 + 4, data=padded.tobytes())
    assert (image_to_bgr(msg) == rgb[..., ::-1]).all()
    msg.encoding = 'bgr8'
    assert (image_to_bgr(msg) == rgb).all()
    with pytest.raises(ValueError):
        image_to_bgr(SimpleNamespace(encoding='mono8', height=1, width=1, step=1, data=b'\0'))
    d = np.arange(h * w, dtype=np.uint16).reshape(h, w)
    dm = SimpleNamespace(encoding='16UC1', height=h, width=w, step=w * 2, data=d.tobytes())
    assert (image_to_depth_mm(dm) == d).all()


def test_latest_frames_takes_only_new_matched_pairs():
    lf = LatestFrames(max_skew_s=0.05)
    assert lf.take() is None and lf.age() is None
    lf.put_color(np.zeros((2, 2, 3), np.uint8), 10.0)
    assert lf.take() is None                      # 깊이가 아직 없음
    lf.put_depth(np.zeros((2, 2), np.uint16), 10.01)
    f = lf.take()
    assert f is not None and f.stamp == 10.0
    assert lf.take() is None                      # 같은 프레임을 두 번 처리하지 않는다
    lf.put_color(np.ones((2, 2, 3), np.uint8), 11.0)
    assert lf.take() is None                      # 깊이와 시각이 너무 어긋남 (11.0 vs 10.01)
    lf.put_depth(np.zeros((2, 2), np.uint16), 11.02)
    assert lf.take().stamp == 11.0
    lf.put_color(np.zeros((2, 2, 3), np.uint8), 12.0); lf.put_color(np.full((2, 2, 3), 7, np.uint8), 12.1)
    lf.put_depth(np.zeros((2, 2), np.uint16), 12.1)
    assert int(lf.take().color[0, 0, 0]) == 7     # 오래된 프레임은 버리고 최신만
    assert 0 <= lf.age() < 1


def synthetic_scene(width=848, fruit_depth=420, floor_depth=450, hole=True):
    """갈색 바닥 위에 파랑 공 하나(가운데 구멍). 848 폭 기준."""
    s = width / 848
    h = int(480 * s)
    hsv_floor = np.full((h, width, 3), (18, 100, 130), np.uint8)
    bgr = cv2.cvtColor(hsv_floor, cv2.COLOR_HSV2BGR)
    depth = np.full((h, width), floor_depth, np.uint16)
    c, r = (int(400 * s), int(300 * s)), int(40 * s)
    blue = cv2.cvtColor(np.full((1, 1, 3), (100, 200, 200), np.uint8), cv2.COLOR_HSV2BGR)[0, 0].tolist()
    cv2.circle(bgr, c, r, blue, -1); cv2.circle(depth, c, r, fruit_depth, -1)
    if hole:
        cv2.circle(bgr, c, int(5 * s), cv2.cvtColor(hsv_floor[:1, :1], cv2.COLOR_HSV2BGR)[0, 0].tolist(), -1)
        cv2.circle(depth, c, int(5 * s), 0, -1)       # 구멍 안은 깊이가 안 나온다
    return bgr, depth


def test_pipeline_finds_fruit_position_and_hole():
    bgr, depth = synthetic_scene()
    dets = PerceptionPipeline(K848, TcpInCamera(None)).process(bgr, depth)
    assert [d.name for d in dets] == ['blue']
    d = dets[0]
    assert d.position_m[2] == pytest.approx(0.42, abs=0.003)
    assert d.position_m[0] == pytest.approx((400 - 424) / 600 * 0.42, abs=0.004)
    assert d.position_m[1] == pytest.approx((300 - 240) / 600 * 0.42, abs=0.004)
    assert d.hole_visible and d.hole_position_m[2] == pytest.approx(0.42, abs=0.003)   # 구멍 둘레 깊이로 윗면 높이를 잡음
    assert abs(d.hole_position_m[0] - d.position_m[0]) < 0.004


def test_pipeline_no_hole():
    bgr, depth = synthetic_scene(hole=False)
    d = PerceptionPipeline(K848, TcpInCamera(None)).process(bgr, depth)[0]
    assert not d.hole_visible and d.hole_position_m is None


def test_pipeline_tcp_relative():
    bgr, depth = synthetic_scene()
    tcp = TcpInCamera(np.array([0.0, 0.0, 0.1]))
    d = PerceptionPipeline(K848, tcp).process(bgr, depth)[0]
    assert d.position_m[2] == pytest.approx(0.32, abs=0.003)     # 카메라에서 0.42 m, TCP 는 0.1 m 앞


def test_pipeline_drops_out_of_range_depth():
    bgr, depth = synthetic_scene(fruit_depth=60, floor_depth=60)   # 6 cm: D435 최소 거리 안쪽
    assert PerceptionPipeline(K848, TcpInCamera(None)).process(bgr, depth) == []


def test_pipeline_scaled_processing_matches_native():
    bgr, depth = synthetic_scene(width=1696)                      # 원본이 2배 크기
    k = Intrinsics(1200.0, 1200.0, 848.0, 480.0, 1696)
    native = PerceptionPipeline(k, TcpInCamera(None), 0).process(bgr, depth)[0]
    small = PerceptionPipeline(k, TcpInCamera(None), 848).process(bgr, depth)[0]
    assert small.position_m == pytest.approx(native.position_m, abs=0.003)
    assert small.hole_visible == native.hole_visible


# --- YOLO 박스 색 검증 (10종) -------------------------------------------------
def _lab_patch(lab, size=200):
    """OpenCV Lab 한 색으로 칠한 BGR 영상."""
    img = np.zeros((size, size, 3), np.uint8)
    img[:] = np.array(lab, np.uint8)
    return cv2.cvtColor(img, cv2.COLOR_LAB2BGR)


def test_verify_class_accepts_reference_colors():
    from glr_camera_server.color_detector import FRUIT_CLASSES, verify_class
    assert set(FRUIT_COLOR_REF) == set(FRUIT_CLASSES) and len(FRUIT_CLASSES) == 10
    for name in FRUIT_CLASSES:
        for ref in FRUIT_COLOR_REF[name]:                    # 기준 색마다 자기 종류로 확인돼야 한다
            v = verify_class(_lab_patch(ref), (0, 0, 200, 200), name)
            assert v.agrees and v.plausible, (name, ref, v.color_class, v.distance)
        v = verify_class(_lab_patch(FRUIT_COLOR_REF[name][0]), (0, 0, 200, 200), name)
        assert v.agrees and v.plausible, (name, v.color_class, v.distance)
        assert v.ranking[0][0] == name


def test_verify_class_flags_wrong_yolo_class():
    from glr_camera_server.color_detector import verify_class
    img = _lab_patch(FRUIT_COLOR_REF["포도"][0])       # 포도 색 영상에 YOLO 가 블루베리라고 한 경우
    v = verify_class(img, (0, 0, 200, 200), "블루베리")
    assert not v.agrees and v.color_class == "포도"
    assert v.yolo_distance > v.distance


def test_verify_class_unknown_color_not_plausible():
    from glr_camera_server.color_detector import verify_class
    img = _lab_patch((60, 90, 200))                    # 어느 과일과도 먼 색
    v = verify_class(img, (0, 0, 200, 200), "레몬")
    assert not v.plausible


def test_verify_class_rejects_unknown_class_and_empty_box():
    from glr_camera_server.color_detector import verify_class
    img = _lab_patch((120, 140, 140))
    with pytest.raises(KeyError):
        verify_class(img, (0, 0, 100, 100), "바나나")
    with pytest.raises(ValueError):
        verify_class(img, (50, 50, 50, 50), "레몬")


def _verdict(img_class, yolo_class):
    from glr_camera_server.color_detector import verify_class
    return verify_class(_lab_patch(FRUIT_COLOR_REF[img_class][0]), (0, 0, 200, 200), yolo_class)


def test_combine_agree_is_ok():
    from glr_camera_server.color_detector import combine
    d = combine("포도", 0.9, _verdict("포도", "포도"))
    assert d.fruit == "포도" and d.status == "ok"


def test_combine_high_conf_disagreement_keeps_yolo_with_warning():
    from glr_camera_server.color_detector import combine
    d = combine("블루베리", 0.9, _verdict("포도", "블루베리"))   # 색은 포도, YOLO 는 높은 신뢰도로 블루베리
    assert d.fruit == "블루베리" and d.status == "warn"


def test_combine_low_conf_clear_color_corrects():
    from glr_camera_server.color_detector import combine
    d = combine("블루베리", 0.5, _verdict("오렌지", "블루베리"))   # 색이 오렌지로 뚜렷
    assert d.fruit == "오렌지" and d.status == "corrected"


def test_combine_low_conf_unclear_color_is_uncertain():
    from glr_camera_server.color_detector import combine, verify_class
    grape, blue = np.array(FRUIT_COLOR_REF["포도"][0], float), np.array(FRUIT_COLOR_REF["블루베리"][1], float)
    mid = tuple(np.round(0.55 * grape + 0.45 * blue))         # 포도와 블루베리 사이 색(조명이 치우친 경우)
    v = verify_class(_lab_patch(mid), (0, 0, 200, 200), "블루베리")
    assert v.color_class == "포도"                            # 색은 근소하게 포도 쪽
    d = combine("블루베리", 0.5, v)
    assert d.fruit is None and d.status == "uncertain"


def test_combine_rejects_mismatched_verdict():
    from glr_camera_server.color_detector import combine
    with pytest.raises(ValueError):
        combine("레몬", 0.9, _verdict("포도", "포도"))


# --- YOLO 경로 파이프라인 (가짜 검출기) ---------------------------------------
class _FakeYolo:
    def __init__(self, boxes):
        self.boxes = boxes

    def detect(self, bgr):
        return self.boxes


def _scene(lab, box=(300, 300, 500, 480), depth_mm=300, size=(1080, 1920)):
    """흰 배경에 과일 색 사각형(가운데 어두운 구멍)과 같은 크기의 깊이."""
    h, w = size
    bgr = np.full((h, w, 3), 220, np.uint8)
    x0, y0, x1, y1 = box
    bgr[y0:y1, x0:x1] = _lab_patch(FRUIT_COLOR_REF[lab][0], 8)[0, 0]
    cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
    bgr[cy - 18:cy + 18, cx - 18:cx + 18] = 30
    depth = np.full((h, w), 500, np.uint16)
    depth[y0:y1, x0:x1] = depth_mm
    depth[cy - 18:cy + 18, cx - 18:cx + 18] = 0       # 구멍 안은 깊이가 안 나온다
    return bgr, depth


K1920 = Intrinsics(1300.0, 1300.0, 960.0, 540.0, 1920)


def test_yolo_pipeline_ok_and_position():
    from glr_camera_server.yolo_detector import YoloBox
    bgr, depth = _scene("포도")
    pl = PerceptionPipeline(K1920, TcpInCamera(None), 0, yolo=_FakeYolo([YoloBox("포도", 0.9, (300, 300, 500, 480))]))
    d, = pl.process(bgr, depth)
    assert d.name == "grape" and d.status == "ok" and d.yolo_class == "grape" and d.color_class == "grape"
    assert d.confidence == pytest.approx(0.9) and d.depth_mm == pytest.approx(300)
    assert d.position_m[2] == pytest.approx(0.3, abs=1e-3)
    assert d.position_m[0] == pytest.approx((400 - 960) * 0.3 / 1300, abs=2e-3)   # 광축에서 왼쪽 -> x 음수
    assert d.hole_visible and d.hole_pixel == pytest.approx((400, 390), abs=4)


def test_yolo_pipeline_high_conf_color_mismatch_warns_but_keeps_yolo():
    from glr_camera_server.yolo_detector import YoloBox
    bgr, depth = _scene("포도")                                    # 색은 포도, YOLO 는 높은 신뢰도로 블루베리
    pl = PerceptionPipeline(K1920, TcpInCamera(None), 0, yolo=_FakeYolo([YoloBox("블루베리", 0.95, (300, 300, 500, 480))]))
    d, = pl.process(bgr, depth)
    assert d.name == "blueberry" and d.status == "warn" and d.color_class == "grape"


def test_yolo_pipeline_low_conf_clear_color_corrects():
    from glr_camera_server.yolo_detector import YoloBox
    bgr, depth = _scene("오렌지")
    pl = PerceptionPipeline(K1920, TcpInCamera(None), 0, yolo=_FakeYolo([YoloBox("블루베리", 0.5, (300, 300, 500, 480))]))
    d, = pl.process(bgr, depth)
    assert d.name == "orange" and d.status == "corrected" and d.yolo_class == "blueberry"


def test_yolo_pipeline_skips_no_depth_and_out_of_range_and_unknown_class():
    from glr_camera_server.yolo_detector import YoloBox
    bgr, depth = _scene("포도")
    box = (300, 300, 500, 480)
    far = np.full_like(depth, 5000)                               # 5 m 는 범위 밖
    nodepth = np.zeros_like(depth)
    for dep in (far, nodepth):
        pl = PerceptionPipeline(K1920, TcpInCamera(None), 0, yolo=_FakeYolo([YoloBox("포도", 0.9, box)]))
        assert pl.process(bgr, dep) == []
    pl = PerceptionPipeline(K1920, TcpInCamera(None), 0, yolo=_FakeYolo([YoloBox("바나나", 0.9, box)]))
    assert pl.process(bgr, depth) == []


def test_fruit_id_table_covers_all_classes():
    from glr_camera_server.color_detector import FRUIT_CLASSES, FRUIT_ID, FRUIT_IDS, FRUIT_NAME_KO
    assert set(FRUIT_ID) == set(FRUIT_CLASSES) and len(set(FRUIT_IDS)) == 10
    assert all(FRUIT_NAME_KO[FRUIT_ID[n]] == n for n in FRUIT_CLASSES)


def test_fit_prototypes_splits_two_looks_and_keeps_tight_class_single():
    from glr_camera_server.color_detector import fit_prototypes
    blueberry = [(102, 129, 101), (100, 129, 100), (100, 129, 100), (144, 125, 106), (139, 125, 107)]   # 꼭지 3장 + 하늘색 2장
    p = fit_prototypes(blueberry)
    assert len(p) == 2 and p[0] == pytest.approx((100, 129, 100), abs=1) and p[1] == pytest.approx((141.5, 125, 106.5), abs=1)
    assert len(fit_prototypes([(184, 132, 121), (186, 132, 121), (183, 132, 121), (186, 131, 121)])) == 1   # 한 모습
    assert len(fit_prototypes(blueberry, max_protos=1)) == 1
    assert len(fit_prototypes([(1, 2, 3)])) == 1                                                            # 표본 1개


def test_color_distance_uses_nearest_prototype():
    from glr_camera_server.color_detector import color_distance
    refs = [(100, 129, 100), (142, 125, 106)]
    assert color_distance((142, 125, 106), refs) == pytest.approx(0.0)
    assert color_distance((100, 129, 100), refs) == pytest.approx(0.0)
    assert color_distance((142, 125, 106), refs) < color_distance((142, 125, 106), refs[0])
    assert color_distance((142, 125, 106), refs[1]) == color_distance((142, 125, 106), [refs[1]])          # 하나·목록 같은 결과


def test_light_blue_blueberry_is_not_confused_with_grape():
    from glr_camera_server.color_detector import verify_class
    v = verify_class(_lab_patch((142, 125, 106)), (0, 0, 200, 200), "블루베리")                          # 꼭지 안 보이는 하늘색 블루베리
    assert v.agrees and v.color_class == "블루베리"


# --- FruitColorConfig (fruit_colors.yaml) -------------------------------------
def _write_cfg(tmp_path, **over):
    import yaml
    data = {"measured": {"date": "t"}, "thresholds": dict(default_config().thresholds),
            "refs": {n: [list(r) for r in rs] for n, rs in default_config().refs.items()}}
    data.update(over)
    f = tmp_path / "fruit_colors.yaml"
    f.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    return str(f)


def test_config_loads_default_file_and_builds_objects():
    cfg = default_config()
    assert set(cfg.refs) == set(__import__("glr_camera_server.fruit_color", fromlist=["x"]).FRUIT_CLASSES)
    assert cfg.thresholds["yolo_high_conf"] == pytest.approx(0.8) and len(cfg.refs["블루베리"]) == 2
    assert cfg.verifier().refs is cfg.refs and cfg.policy().high_conf == pytest.approx(0.8)


def test_config_env_path_roundtrip_and_thresholds_change_behavior(tmp_path):
    from glr_camera_server.fruit_color import FruitColorConfig
    thr = dict(default_config().thresholds, yolo_high_conf=0.99)
    path = _write_cfg(tmp_path, thresholds=thr)
    cfg = FruitColorConfig.load(environ={"GLR_FRUIT_COLORS": path})
    assert cfg.path == path and cfg.policy().high_conf == pytest.approx(0.99)
    out = cfg.dump(str(tmp_path / "out.yaml"))
    again = FruitColorConfig.load(out)
    assert again.refs == cfg.refs
    assert again.thresholds == cfg.thresholds


def test_config_rejects_bad_files(tmp_path):
    from glr_camera_server.fruit_color import FruitColorConfig
    with pytest.raises(FileNotFoundError):
        FruitColorConfig.load(str(tmp_path / "none.yaml"))
    refs = {n: [list(r) for r in rs] for n, rs in default_config().refs.items()}
    refs.pop("포도")
    with pytest.raises(ValueError, match="포도"):
        FruitColorConfig.load(_write_cfg(tmp_path, refs=refs))
    refs2 = {n: [list(r) for r in rs] for n, rs in default_config().refs.items()}
    refs2["바나나"] = [[1, 2, 3]]
    with pytest.raises(ValueError, match="바나나"):
        FruitColorConfig.load(_write_cfg(tmp_path, refs=refs2))
    with pytest.raises(ValueError, match="max_dist"):
        FruitColorConfig.load(_write_cfg(tmp_path, thresholds={k: v for k, v in default_config().thresholds.items() if k != "max_dist"}))
