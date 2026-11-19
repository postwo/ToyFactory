"""손을 놓는 동작으로 적재 판정 (release.py).

합성 손은 손가락 관절 3개를 같은 각도로 굽혀 만든다. 관절 각도가 θ 이면 finger_curl 은 θ/π 다.
"""
from dataclasses import dataclass

import numpy as np
import pytest

from kit_transfer import CancelReason, KitEventType
from kit_transfer.release import ReleaseConfig, ReleaseState, ReleaseTracker, finger_curl

FPS = 30.0
STEP = 1.0 / FPS
GRIP = 0.40     # 박스를 쥔 손
OPEN = 0.10     # 편 손


@dataclass(frozen=True)
class Pose:
    world: np.ndarray
    bbox_area: float = 1.0


def make_hand(curl, rng=None, noise=0.0, size=1.0):
    """굽힘이 curl 인 오른손 world 좌표 (21, 3). 손바닥은 x-y 평면, 손가락은 -z 쪽으로 굽는다."""
    theta = curl * np.pi
    p = np.zeros((21, 3))
    p[1:5] = [[-0.03, 0.02, 0], [-0.045, 0.04, 0], [-0.055, 0.06, 0], [-0.06, 0.08, 0]]   # 엄지
    for base, x in zip((5, 9, 13, 17), (-0.03, -0.01, 0.01, 0.03)):
        p[base] = [x, 0.09, 0.0]
        u = p[base] / np.linalg.norm(p[base])     # 손목 → 손가락 뿌리 방향
        w = np.array([0.0, 0.0, -1.0])            # 손바닥 쪽
        for j, length in enumerate((0.04, 0.025, 0.02)):
            # 관절마다 θ 씩 손바닥 쪽으로 더 꺾는다. 이웃한 마디 사이 각도가 정확히 θ 가 된다.
            d = np.cos((j + 1) * theta) * u + np.sin((j + 1) * theta) * w
            p[base + j + 1] = p[base + j] + length * d
    if noise:
        p = p + rng.normal(0, noise, p.shape)
    return Pose(p, size)


def frames(curl_from, curl_to=None, seconds=0.5):
    """seconds 동안 굽힘을 curl_from 에서 curl_to 로 바꾸는 프레임들."""
    curl_to = curl_from if curl_to is None else curl_to
    n = max(1, int(round(seconds * FPS)))
    return [[make_hand(curl_from + (curl_to - curl_from) * (i + 1) / n)] for i in range(n)]


def gone(seconds):
    return [[] for _ in range(max(1, int(round(seconds * FPS))))]


def run(seq, tracker=None, armed=True):
    tracker = tracker or ReleaseTracker()
    tracker.set_armed(armed)
    events = []
    for i, hands in enumerate(seq):
        e = tracker.update(i * STEP, hands)
        if e is not None:
            events.append(e)
    return events, tracker


def 정상_놓기():
    """쥐고 들어와 1초 머물렀다가 0.3초에 걸쳐 펴고, 0.5초 뒤 손을 뺀다."""
    return frames(GRIP, seconds=1.0) + frames(GRIP, OPEN, 0.3) + frames(OPEN, seconds=0.5) + gone(0.5)


# ---- 굽힘 값 ----

def test_finger_curl_은_관절_각도를_따른다():
    assert finger_curl(make_hand(0.0).world) < 0.01
    assert finger_curl(make_hand(GRIP).world) == pytest.approx(GRIP, abs=0.01)


def test_finger_curl_은_손_크기와_회전에_흔들리지_않는다():
    w = make_hand(0.3).world
    a = np.deg2rad(40)
    rot = np.array([[np.cos(a), -np.sin(a), 0], [np.sin(a), np.cos(a), 0], [0, 0, 1]])
    assert finger_curl(1.7 * w @ rot.T) == pytest.approx(finger_curl(w), abs=1e-6)


# ---- 전달 ----

def test_쥐었다_펴면_HANDED_OVER():
    events, tracker = run(정상_놓기())
    assert [e.event for e in events] == [KitEventType.HANDED_OVER]
    assert tracker.state is ReleaseState.IDLE


def test_펴자마자_손을_빼도_HANDED_OVER():
    seq = frames(GRIP, seconds=1.0) + frames(GRIP, OPEN, 0.2) + gone(0.5)
    events, _ = run(seq)
    assert [e.event for e in events] == [KitEventType.HANDED_OVER]


def test_놓는_순간은_펴기_시작한_직후로_잡힌다():
    events, _ = run(정상_놓기())
    open_start = 1.0
    # 펴는 데 0.3초, 확인 0.2초. 그 사이 어딘가에서 확정된다.
    assert open_start < events[0].stamp <= open_start + 0.3 + 0.2 + STEP


def test_쥔_채로_나가면_가져간_것():
    seq = frames(GRIP, seconds=1.0) + gone(1.0)
    events, _ = run(seq)
    assert [(e.event, e.reason) for e in events] == [(KitEventType.CANCELLED, CancelReason.OUT_OF_ZONE)]


def test_쥔_채로_5초를_넘기면_TIMEOUT():
    events, _ = run(frames(GRIP, seconds=6.0))
    assert [(e.event, e.reason) for e in events] == [(KitEventType.CANCELLED, CancelReason.TIMEOUT)]


def test_잠깐_가려져도_취소하지_않는다():
    seq = frames(GRIP, seconds=0.8) + gone(0.3) + frames(GRIP, seconds=0.3) + frames(GRIP, OPEN, 0.3) \
        + frames(OPEN, seconds=0.5)
    events, _ = run(seq)
    assert [e.event for e in events] == [KitEventType.HANDED_OVER]


def test_고쳐_잡기는_놓기가_아니다():
    """조금 폈다가 (open_delta 미만) 다시 쥐는 것은 놓은 것이 아니다."""
    seq = frames(GRIP, seconds=1.0)
    for _ in range(3):
        seq += frames(GRIP, GRIP - 0.08, 0.2) + frames(GRIP - 0.08, GRIP, 0.2)
    events, tracker = run(seq)
    assert events == []
    assert tracker.state is ReleaseState.GRIPPING


def test_떨림으로는_놓기가_나오지_않는다():
    rng = np.random.default_rng(0)
    seq = [[make_hand(GRIP, rng, noise=0.002)] for _ in range(int(3 * FPS))]
    events, tracker = run(seq)
    assert events == []
    assert tracker.state is ReleaseState.GRIPPING


def test_떨림이_있어도_놓기는_잡힌다():
    rng = np.random.default_rng(1)
    curls = [GRIP] * 30 + list(np.linspace(GRIP, OPEN, 9)) + [OPEN] * 15
    seq = [[make_hand(c, rng, noise=0.002)] for c in curls]
    events, _ = run(seq)
    assert [e.event for e in events] == [KitEventType.HANDED_OVER]


# ---- 아무 일도 없어야 하는 경우 ----

def test_편_손이_지나가기만_하면_아무것도_없다():
    events, _ = run(frames(OPEN, seconds=1.0) + gone(0.5))
    assert events == []


def test_짧게_쥔_손은_세지_않는다():
    seq = frames(GRIP, seconds=0.2) + frames(OPEN, seconds=0.5)
    events, _ = run(seq)
    assert events == []


def test_KIT_READY_가_아니면_보지_않는다():
    events, tracker = run(정상_놓기(), armed=False)
    assert events == []
    assert tracker.state is ReleaseState.IDLE


def test_한_번_놓은_뒤_손이_남아_있으면_다시_세지_않는다():
    seq = 정상_놓기()[:-15] + frames(OPEN, GRIP, 0.3) + frames(GRIP, seconds=1.0) + frames(GRIP, OPEN, 0.3) \
        + frames(OPEN, seconds=0.5)
    events, _ = run(seq)
    assert [e.event for e in events] == [KitEventType.HANDED_OVER]


def test_손을_뺐다가_다시_오면_다시_센다():
    events, _ = run(정상_놓기() + 정상_놓기())
    assert [e.event for e in events] == [KitEventType.HANDED_OVER] * 2


def test_손이_둘이면_큰_손을_본다():
    big = frames(GRIP, seconds=1.0) + frames(GRIP, OPEN, 0.3) + frames(OPEN, seconds=0.5)
    seq = [[make_hand(OPEN, size=0.2), b[0]] for b in big]
    events, _ = run(seq)
    assert [e.event for e in events] == [KitEventType.HANDED_OVER]


# ---- 설정 ----

@pytest.mark.parametrize("kwargs", [
    dict(grip_curl=0.0), dict(grip_curl=1.0), dict(open_delta=0.0), dict(open_delta=0.5),
    dict(timeout_seconds=0.1), dict(smoothing=0.0), dict(lost_grace_seconds=-1),
])
def test_잘못된_설정은_거부한다(kwargs):
    with pytest.raises(ValueError):
        ReleaseConfig(**kwargs)
