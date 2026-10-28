import numpy as np
from hand_gesture.detector import Hand
from hand_gesture.features import CombinedFeatures, HandShapeFeatures, LandmarkAugmenter, OrientationFeatures, ShapeFeatures
from hand_gesture.labels import Gesture
from synthetic import make_hand, random_rotation


def test_dim_matches_output(rng):
    f = HandShapeFeatures()
    assert f(make_hand(Gesture.OPEN, rng)).shape == (f.dim,)


def test_shape_invariant_to_rotation_scale_translation(rng):
    f = ShapeFeatures()
    hand = make_hand(Gesture.SHAKA, rng, rotate=False)
    moved = (hand.world @ random_rotation(rng, 90).T) * 1.7 + np.array([0.1, -0.2, 0.3])
    np.testing.assert_allclose(f.extract(hand.world, "Right"), f.extract(moved, "Right"), atol=1e-4)


def test_orientation_tells_pointing_up_from_pointing_side(rng):
    f = OrientationFeatures()
    index_dir = lambda hand: f.extract(hand.world, hand.handedness)[3:6]   # (|x|, y, z)
    side = [index_dir(make_hand(Gesture.POINT_SIDE, rng, noise=0, left=bool(i % 2))) for i in range(10)]
    up = [index_dir(make_hand(Gesture.OTHER, rng, noise=0)) for _ in range(10)]
    assert min(d[0] for d in side) > 0.7        # 좌·우 어느 쪽이든 |x|가 큼
    assert max(abs(d[1]) for d in side) < 0.7


def test_left_hand_equals_mirrored_right(rng):
    f = HandShapeFeatures()
    right = make_hand(Gesture.POINT_SIDE, rng, rotate=False)
    mirrored = right.world * np.array([-1, 1, 1], dtype=np.float32)
    np.testing.assert_allclose(f.extract(right.world, "Right"), f.extract(mirrored, "Left"), atol=1e-5)


def test_joint_angles_separate_open_and_closed(rng):
    f = ShapeFeatures()
    angles = lambda g: f.joint_angles(f.palm_frame(make_hand(g, rng, noise=0).world, "Right")[0])
    assert angles(Gesture.CLOSED)[3:].mean() > angles(Gesture.OPEN)[3:].mean() + 0.2


def test_augmenter_keeps_labels_and_groups(rng):
    world = np.stack([make_hand(Gesture.OPEN, rng).world for _ in range(5)])
    hd, labels, groups = np.array(["Right"] * 5), np.array(["OPEN"] * 5), np.arange(5)
    w, h, y, g = LandmarkAugmenter(copies=2)(world, hd, labels, groups)
    assert len(w) == len(h) == len(y) == len(g) == 15
    np.testing.assert_array_equal(g[5:10], groups)
    assert not np.allclose(w[5:10], world)


def test_degenerate_hand_does_not_crash():
    out = HandShapeFeatures()(Hand(np.zeros((21, 3), np.float32), np.zeros((21, 3), np.float32), "Right"))
    assert np.isfinite(out).all()


def test_default_features_are_shape_plus_orientation(rng):
    hand = make_hand(Gesture.THUMB_UP, rng)
    default = HandShapeFeatures()
    parts = [ShapeFeatures(), OrientationFeatures()]
    np.testing.assert_array_equal(default(hand), np.concatenate([p(hand) for p in parts]))
    assert default.dim == sum(p.dim for p in parts)
    assert default.signature == "hand_shape:v2"            # 저장된 모델과 호환
    assert CombinedFeatures(*parts).signature == "shape:v1+orientation:v1"


def test_shape_only_features_work_without_orientation(rng):
    f = CombinedFeatures(ShapeFeatures())
    assert f(make_hand(Gesture.OPEN, rng)).shape == (f.dim,) == (87,)
