"""키트박스 구역에 박스가 있는지 영상으로 판단.

계획안 9장이 손 모양만으로는 빈손과 박스 든 손을 가르기 어렵다고 보고, 키트박스 구역의
박스 유무를 함께 보라고 정해 두었다. 실제로 학습해 보니 박스 든 손 recall 이 0.6~0.7 이라
손 분류기만으로는 "빈손을 박스 든 손으로 오인 0회"(M1)를 맞출 수 없다.

판단 방법은 기준 사진과의 비교다. KIT_READY 때(박스가 놓여 있을 때) 그 구역을 찍어 두고,
뒤 프레임과 견준다. 기준과 비슷하면 박스가 그대로 있는 것이고, 많이 달라졌으면 나간 것이다.
"빈 구역"을 따로 찍을 필요가 없어 운영이 간단하다.

한계: 밝기 보정은 구역 전체가 고르게 밝아지거나 어두워지는 것만 지운다. 대비가 달라지는
변화(그림자가 한쪽에만 지는 경우 등)는 못 지우므로 작업대 조명은 고정하는 편이 낫다.

cv2 를 쓰지 않고 NumPy 만 쓴다. 카메라 없이 합성 프레임으로 전부 시험할 수 있다.
"""
import logging
from dataclasses import dataclass

import numpy as np

from .observations import SceneObservation
from .zones import KIT_BOX, Zone

log = logging.getLogger(__name__)

# 화각을 LIMO 적재함 위로 좁힌 판에서는 화면 전체가 적재함이라 구역을 나누지 않는다.
WHOLE_FRAME = Zone("whole_frame", "화면 전체", 0.0, 0.0, 1.0, 1.0)


@dataclass(frozen=True)
class BoxPresenceConfig:
    grid: int = 32              # 구역을 grid x grid 칸으로 줄여서 비교 (해상도와 무관해짐)
    pixel_threshold: float = 18.0   # 칸 밝기가 이만큼 달라야 '바뀐 칸' (0~255 기준)
    # 바뀐 칸이 이 비율을 넘으면 박스가 나간 것으로 본다.
    # 합성 프레임으로 재보면 박스가 구역의 16%를 덮을 때 0.18, 25% 이상이면 0.9 를 넘는다.
    # (밝기 보정 때문에 박스가 커지면 배경 칸까지 함께 달라져 비율이 급히 뛴다)
    # 작게 잡은 박스도 잡히도록 0.12 로 둔다. 실제 영상에서 다시 맞춰야 하는 값이다.
    change_ratio: float = 0.12
    confirm_frames: int = 3         # 이만큼 연속 같은 결과여야 판단을 바꾼다 (깜빡임 방지)

    def __post_init__(self):
        if self.grid < 2:
            raise ValueError("grid 는 2 이상이어야 합니다.")
        if not 0 < self.change_ratio <= 1:
            raise ValueError("change_ratio 는 0 초과 1 이하여야 합니다.")
        if self.pixel_threshold < 0:
            raise ValueError("pixel_threshold 는 0 이상이어야 합니다.")
        if self.confirm_frames < 1:
            raise ValueError("confirm_frames 는 1 이상이어야 합니다.")


def zone_patch(frame, zone, grid):
    """구역을 잘라 grid x grid 밝기 격자로 줄인다.

    frame: (H, W) 또는 (H, W, C). 채널이 있으면 평균해서 밝기로 본다.
    전체 밝기를 빼서 조명이 고르게 밝아지거나 어두워지는 것에 흔들리지 않게 한다.
    """
    frame = np.asarray(frame)
    if frame.ndim not in (2, 3) or frame.size == 0:
        raise ValueError("(H, W) 또는 (H, W, C) 이미지가 필요합니다.")
    h, w = frame.shape[:2]
    x0, x1 = int(zone.x0 * w), max(int(zone.x1 * w), int(zone.x0 * w) + grid)
    y0, y1 = int(zone.y0 * h), max(int(zone.y1 * h), int(zone.y0 * h) + grid)
    crop = frame[y0:min(y1, h), x0:min(x1, w)]
    if crop.shape[0] < grid or crop.shape[1] < grid:
        raise ValueError(f"구역이 너무 작습니다 ({crop.shape[1]}x{crop.shape[0]}, grid={grid}).")
    gray = crop.mean(axis=2) if crop.ndim == 3 else crop
    gray = gray.astype(np.float64)

    ys = np.linspace(0, gray.shape[0], grid + 1).astype(int)
    xs = np.linspace(0, gray.shape[1], grid + 1).astype(int)
    cells = np.add.reduceat(np.add.reduceat(gray, ys[:-1], axis=0), xs[:-1], axis=1)
    counts = np.outer(np.diff(ys), np.diff(xs))
    patch = cells / counts
    return patch - patch.mean()      # 조명 보정


class BoxPresence:
    """기준 사진과 비교해 박스 유무를 알려 준다.

        p = BoxPresence(zones)                    # 키트박스 구역 (박스가 있는 모습을 기준으로)
        p.arm(frame)                  # KIT_READY: 지금 모습을 기준으로 찍는다
        p.update(frame)               # 프레임마다. True=있음, False=없음, None=기준 없음
        tracker.update(t, hands, p.scene())

    쓰는 자리가 둘이고, 기준 사진의 방향이 서로 반대다.

        키트박스 구역    BoxPresence(zones)       박스가 **있는** 모습을 기준으로 찍어,
                                                 많이 달라지면 "나갔다"
        LIMO 적재함      BoxPresence.limo_deck()  **빈** 적재함을 기준으로 찍어,
                                                 많이 달라지면 "생겼다"

    손이 구역을 지날 때는 차이가 크게 나므로, hand_in_zone=True 를 주면 판단을 멈추고
    직전 값을 유지한다. 두 자리 모두 판단이 쓰이는 시점에는 손이 그 구역에 없다 —
    키트박스 구역은 손이 LIMO 로 간 뒤이고, LIMO 적재함은 손이 화면에서 나간 뒤다.
    """

    def __init__(self, where, config=None, reference_has_box=True, zone=KIT_BOX):
        """where: Zones 모음(그러면 zone 이름의 구역을 본다) 또는 볼 구역 Zone 하나.

        reference_has_box: 기준 사진에 박스가 있나. False 면 판단이 뒤집힌다.
        """
        self.zone = where if isinstance(where, Zone) else where[zone]
        self.reference_has_box = bool(reference_has_box)
        self.config = config or BoxPresenceConfig()
        self.reset()

    @classmethod
    def limo_deck(cls, config=None, zone=None):
        """LIMO 적재함용. 화각이 적재함 위만 보므로 기본은 화면 전체를 본다.

        빈 적재함을 기준으로 찍으므로 arm() 은 **박스가 없을 때** 불러야 한다.
        """
        return cls(zone or WHOLE_FRAME, config, reference_has_box=False)

    def reset(self):
        self._reference = None
        self._present = None      # 확정된 판단
        self._pending = None      # 바뀌려는 판단
        self._streak = 0
        self.change_ratio = 0.0   # 마지막으로 잰 변화 비율 (화면 표시·튜닝용)

    @property
    def armed(self):
        return self._reference is not None

    @property
    def present(self):
        return self._present

    def arm(self, frame):
        """지금 구역 모습을 기준 삼는다 (박스가 있는 모습, limo_deck 이면 빈 모습)."""
        self._reference = zone_patch(frame, self.zone, self.config.grid)
        self._present = self.reference_has_box
        self._pending = None
        self._streak = 0
        self.change_ratio = 0.0
        return self

    def disarm(self):
        self.reset()

    def update(self, frame, hand_in_zone=False):
        """프레임 하나를 넣는다. True=박스 있음, False=없음, None=기준이 없어 판단 불가."""
        if self._reference is None:
            return None
        if hand_in_zone:
            return self._present      # 손이 가리는 동안은 직전 판단을 유지

        patch = zone_patch(frame, self.zone, self.config.grid)
        changed = np.abs(patch - self._reference) > self.config.pixel_threshold
        self.change_ratio = float(changed.mean())
        # 덜 변했으면 기준 사진 그대로다. 그게 '있음'인지 '없음'인지는 기준 사진이 정한다.
        guess = (self.change_ratio <= self.config.change_ratio) == self.reference_has_box

        if guess == self._present:
            self._pending, self._streak = None, 0
            return self._present
        if guess != self._pending:
            self._pending, self._streak = guess, 1
        else:
            self._streak += 1
        if self._streak >= self.config.confirm_frames:
            self._present = guess
            self._pending, self._streak = None, 0
            log.debug("박스 유무 바뀜: %s (변화 %.2f)", self._present, self.change_ratio)
        return self._present

    def scene(self):
        """전달 추적에 넣을 SceneObservation.

        기준이 없을 때는 양쪽 다 **막는 쪽**으로 둔다. 키트박스 구역은 "박스가 그대로 있다"(True),
        LIMO 적재함은 "박스가 안 올라왔다"(False) 가 막는 쪽이다. 모르는 상태에서 빈 LIMO 를
        출발시키는 것보다, 기준을 못 찍었으면 아무 전달도 성립하지 않는 편이 안전하다.
        """
        if self.reference_has_box:
            return SceneObservation(box_in_kit_zone=True if self._present is None else self._present)
        return SceneObservation(box_on_limo_deck=False if self._present is None else self._present)
