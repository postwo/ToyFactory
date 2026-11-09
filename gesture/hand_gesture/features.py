"""손 랜드마크 → 분류기 입력 특징값.

새 특징값을 만들려면 FeatureExtractor를 상속하고 version을 올리면 됨. 여러 개는 CombinedFeatures로 조합.
분류기 파일에 이름과 버전이 저장되어, 다른 특징값으로 학습한 모델은 불러올 때 거부됨.
"""
from abc import ABC, abstractmethod

import numpy as np

from .config import TrainConfig
from .detector import FINGERS, INDEX, MIDDLE, PINKY, THUMB, TIPS, WRIST

_EPS = 1e-9


class FeatureExtractor(ABC):
    name = "base"
    version = 0

    @property
    @abstractmethod
    def dim(self):
        ...

    @abstractmethod
    def extract(self, world, handedness):
        """world (21, 3), 'Left'|'Right' → 1차원 특징값."""

    def __call__(self, hand):
        return self.extract(hand.world, hand.handedness)

    def transform(self, world_batch, handedness_batch):
        return np.stack([self.extract(w, h) for w, h in zip(world_batch, handedness_batch)]).astype(np.float32)

    @property
    def signature(self):
        return f"{self.name}:v{self.version}"


class ShapeFeatures(FeatureExtractor):
    """손 모양만 남기고 위치·크기·방향·좌우를 모두 없앤 특징값 87개.

    1. 손바닥 좌표계 좌표 (63): 손목을 원점, 손목→중지 뿌리를 y축, 손바닥 법선을 z축으로 하는
       좌표계로 3D 회전. 손을 기울이거나 손바닥/손등을 보여도 같은 값이 나옴. 손 크기로 나눔
    2. 관절 굽힘 각도 (15): 손가락마다 관절 3개. 손가락이 펴졌는지 접혔는지를 직접 나타내므로
       손가락 모양 구분에 가장 강한 특징
    3. 끝마디 거리 (9): 손가락 끝↔손목 5개, 엄지 끝↔다른 손가락 끝 4개 (주먹과 반쯤 쥔 손 구분)

    왼손은 x를 뒤집어 오른손으로 바꾼 뒤 계산하므로 양손 데이터를 함께 학습할 수 있음.
    """

    name = "shape"
    version = 1
    dim = 63 + 15 + 9

    @staticmethod
    def palm_frame(world, handedness):
        p = np.asarray(world, dtype=np.float64).reshape(21, 3)
        p = p - p[WRIST]
        if handedness == "Left":
            p[:, 0] = -p[:, 0]
        y = p[MIDDLE[0]]
        scale = np.linalg.norm(y) + _EPS
        y = y / scale
        across = p[INDEX[0]] - p[PINKY[0]]
        z = np.cross(across, y)
        z = z / (np.linalg.norm(z) + _EPS)
        x = np.cross(y, z)
        return (p @ np.stack([x, y, z]).T) / scale, scale

    @staticmethod
    def joint_angles(p):
        """각 손가락의 관절 3개 굽힘 각도, 0(일직선)~1(완전히 꺾임)."""
        angles = []
        for finger in FINGERS:
            chain = p[[WRIST, *finger]]
            seg = np.diff(chain, axis=0)                       # 4개 마디
            a, b = seg[:-1], seg[1:]
            cos = (a * b).sum(1) / (np.linalg.norm(a, axis=1) * np.linalg.norm(b, axis=1) + _EPS)
            angles.append(np.arccos(np.clip(cos, -1.0, 1.0)) / np.pi)
        return np.concatenate(angles)

    @staticmethod
    def tip_distances(p):
        tips = p[list(TIPS)]
        to_wrist = np.linalg.norm(tips - p[WRIST], axis=1)
        thumb_to_tips = np.linalg.norm(tips[1:] - tips[0], axis=1)
        return np.concatenate([to_wrist, thumb_to_tips])

    def extract(self, world, handedness):
        p, _ = self.palm_frame(world, handedness)
        return np.concatenate([p.reshape(-1), self.joint_angles(p), self.tip_distances(p)]).astype(np.float32)


class OrientationFeatures(FeatureExtractor):
    """손 방향 특징값 9개: 엄지, 검지, 손바닥 위쪽(손목→중지 뿌리)이 카메라 좌표에서 향하는 단위 벡터.

    ShapeFeatures는 손 방향을 일부러 없앤 값이라 '검지 위로'와 '검지 옆으로', '엄지 위로'와
    '엄지 옆으로'를 구분할 수 없어서 따로 둠. 옆 가리키기는 좌·우 모두 같은 라벨이므로 x는 절댓값을 씀.
    """

    name = "orientation"
    version = 1
    dim = 9

    @staticmethod
    def orientation(world, handedness):
        """엄지·검지·손바닥 위쪽의 카메라 좌표 방향 (x는 절댓값, 왼손은 x를 뒤집은 뒤 계산)."""
        p = np.asarray(world, dtype=np.float64).reshape(21, 3)
        if handedness == "Left":
            p = p * np.array([-1.0, 1.0, 1.0])
        axes = (p[THUMB[-1]] - p[THUMB[0]], p[INDEX[-1]] - p[INDEX[0]], p[MIDDLE[0]] - p[WRIST])
        units = [a / (np.linalg.norm(a) + _EPS) for a in axes]
        return np.concatenate([[abs(u[0]), u[1], u[2]] for u in units])

    def extract(self, world, handedness):
        return self.orientation(world, handedness).astype(np.float32)


class CombinedFeatures(FeatureExtractor):
    """여러 추출기의 특징값을 이어 붙임. 하나만 빼서 효과를 비교해 볼 수 있음.

    signature는 '이름:v버전'을 +로 이은 값. 부품의 특징값이 바뀌면 그 부품의 version을 올릴 것.
    """

    def __init__(self, *extractors):
        if not extractors:
            raise ValueError("추출기가 하나 이상 필요합니다.")
        self.extractors = extractors

    @property
    def dim(self):
        return sum(e.dim for e in self.extractors)

    @property
    def signature(self):
        return "+".join(e.signature for e in self.extractors)

    def extract(self, world, handedness):
        return np.concatenate([e.extract(world, handedness) for e in self.extractors]).astype(np.float32)


class HandShapeFeatures(CombinedFeatures):
    """기본 특징값 96개 = ShapeFeatures 87 + OrientationFeatures 9.

    저장된 모델과의 호환을 위해 예전 이름과 버전(hand_shape:v2)을 그대로 씀. 부품의 값이 바뀌면 올릴 것.
    """

    name = "hand_shape"
    version = 2

    def __init__(self):
        super().__init__(ShapeFeatures(), OrientationFeatures())

    @property
    def signature(self):
        return FeatureExtractor.signature.fget(self)


class LandmarkAugmenter:
    """학습 데이터 증강: world 좌표에 작은 잡음을 더한 복사본을 만듦.

    특징값이 회전·크기에 불변이라 회전 증강은 의미가 없고, MediaPipe 검출 떨림을 흉내 내는
    잡음만 더함. 학습 데이터에만 쓰고 시험 데이터에는 쓰지 않음.
    """

    def __init__(self, copies=None, noise_m=None, seed=None):
        """안 준 값은 TrainConfig의 기본값."""
        d = TrainConfig()
        self.copies = d.augment_copies if copies is None else copies
        self.noise_m = d.augment_noise_m if noise_m is None else noise_m
        self._rng = np.random.default_rng(d.seed if seed is None else seed)

    @classmethod
    def from_config(cls, config):
        return cls(config.augment_copies, config.augment_noise_m, config.seed)

    def __call__(self, world, handedness, labels, groups):
        if self.copies <= 0:
            return world, handedness, labels, groups
        noisy = [world + self._rng.normal(0, self.noise_m, world.shape).astype(np.float32)
                 for _ in range(self.copies)]
        rep = self.copies + 1
        return (np.concatenate([world, *noisy]), np.tile(handedness, rep),
                np.tile(labels, rep), np.tile(groups, rep))
