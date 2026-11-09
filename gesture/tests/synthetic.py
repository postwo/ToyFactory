"""테스트용 가짜 손: 손가락마다 펴짐/접힘을 지정해 world 좌표를 만듦 (오른손, 미터 단위, y 아래 방향)."""
import numpy as np

from hand_gesture.detector import Hand
from hand_gesture.labels import Gesture

# 라벨별 (엄지, 검지, 중지, 약지, 새끼가 펴졌는지, 손을 화면에서 z축으로 돌린 각도). 변형이 여러 개면 무작위로 하나 고름
SHAPES = {
    Gesture.OPEN: [((1, 1, 1, 1, 1), 0)],
    Gesture.CLOSED: [((0, 0, 0, 0, 0), 0)],
    Gesture.OK_SIGN: [((0, 0, 1, 1, 1), 0)],             # 엄지·검지로 고리, 나머지 폄
    Gesture.THUMB_UP: [((1, 0, 0, 0, 0), 0)],
    Gesture.POINT_SIDE: [((0, 1, 0, 0, 0), 90), ((0, 1, 0, 0, 0), -90)],   # 검지로 왼쪽·오른쪽
    Gesture.SHAKA: [((1, 0, 0, 0, 1), 0)],
    Gesture.OTHER: [((0, 1, 0, 0, 0), 0),                # 검지만 위로
                    ((0, 1, 1, 0, 0), 0),
                    ((1, 1, 1, 1, 0), 0),
                    ((1, 0, 0, 0, 0), 90)],              # 엄지를 옆으로 둔 주먹
}

_BASES = np.array([[0.025, -0.02, 0], [0.022, -0.09, 0], [0.0, -0.095, 0], [-0.02, -0.09, 0], [-0.038, -0.08, 0]])
_DIRS = np.array([[0.8, -0.6, 0], [0.1, -1, 0], [0, -1, 0], [-0.1, -1, 0], [-0.25, -1, 0]])
_LENGTHS = np.array([[0.035, 0.03, 0.025], [0.04, 0.025, 0.02], [0.045, 0.028, 0.022],
                     [0.042, 0.026, 0.02], [0.032, 0.02, 0.018]])


def make_world(extended, rng=None, noise=0.0, bend_deg=80.0):
    rng = rng or np.random.default_rng()
    pts = np.zeros((21, 3))
    for f, (base, d, lengths, ext) in enumerate(zip(_BASES, _DIRS, _LENGTHS, extended)):
        d = d / np.linalg.norm(d)
        bend = np.deg2rad(5.0 if ext else bend_deg) + rng.normal(0, 0.08)
        pts[1 + 4 * f] = base
        p, theta = base.copy(), 0.0
        for k, length in enumerate(lengths):
            theta += bend
            p = p + length * (np.cos(theta) * d + np.sin(theta) * np.array([0, 0, 1.0]))
            pts[2 + 4 * f + k] = p
    return (pts + rng.normal(0, noise, pts.shape)).astype(np.float32)


def random_rotation(rng, max_deg=40.0):
    ax = rng.normal(size=3)
    ax /= np.linalg.norm(ax)
    a = np.deg2rad(rng.uniform(-max_deg, max_deg))
    K = np.array([[0, -ax[2], ax[1]], [ax[2], 0, -ax[0]], [-ax[1], ax[0], 0]])
    return np.eye(3) + np.sin(a) * K + (1 - np.cos(a)) * K @ K


def make_hand(gesture, rng=None, noise=0.002, left=False, rotate=True):
    rng = rng or np.random.default_rng()
    extended, roll_deg = SHAPES[gesture][rng.integers(len(SHAPES[gesture]))]
    world = make_world(extended, rng, noise)
    a = np.deg2rad(roll_deg)
    world = world @ np.array([[np.cos(a), -np.sin(a), 0], [np.sin(a), np.cos(a), 0], [0, 0, 1]]).T
    if rotate:
        world = world @ random_rotation(rng).T
    if left:
        world[:, 0] = -world[:, 0]
    world = world.astype(np.float32)
    image = (world * 2.5 + np.array([0.5, 0.6, 0.0])).astype(np.float32)
    return Hand(landmarks=image, world=world, handedness="Left" if left else "Right")
