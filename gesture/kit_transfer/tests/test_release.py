"""손을 놓는 동작으로 적재 판정 (release.py).

합성 손은 손가락 관절 3개를 같은 각도로 굽혀 만든다. 관절 각도가 θ 이면 finger_curl 은 θ/π 다.
"""
from dataclasses import dataclass

import numpy as np
import pytest

from kit_transfer import CancelReason, KitEventType, SceneObservation
from kit_transfer.release import ReleaseConfig, ReleaseState, ReleaseTracker, Verdict, finger_curl, judge

FPS = 30.0
STEP = 1.0 / FPS
GRIP = 0.25     # 박스를 쥔 손 (실카메라 0.23~0.32)
OPEN = 0.15     # 편 손 (실카메라 0.10~0.18)
TOP, BOTTOM = 0.2, 0.6      # 화면 위 (들어오는 곳), LIMO 위 손 높이


@dataclass(frozen=True)
class Pose:
    world: np.ndarray
    bbox_area: float = 1.0
    y: float = BOTTOM

    @property
    def center(self):
        return (0.5, self.y)


def make_hand(curl, rng=None, noise=0.0, size=1.0, y=None):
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
    return Pose(p, size, BOTTOM if y is None else y)


def frames(curl_from, curl_to=None, seconds=0.5, y_from=BOTTOM, y_to=None):
    """seconds 동안 굽힘을 curl_from → curl_to, 손 높이를 y_from → y_to 로 바꾸는 프레임들."""
    curl_to = curl_from if curl_to is None else curl_to
    y_to = y_from if y_to is None else y_to
    n = max(1, int(round(seconds * FPS)))
    lerp = lambda a, b, i: a + (b - a) * (i + 1) / n
    return [[make_hand(lerp(curl_from, curl_to, i), y=lerp(y_from, y_to, i))] for i in range(n)]


def down(curl_from, curl_to=None, seconds=0.6):
    return frames(curl_from, curl_to, seconds, TOP, BOTTOM)


def up(curl_from, curl_to=None, seconds=0.6):
    """올라가며 나간다. 굽힘은 올라가는 앞쪽 절반에 바뀐다 (실카메라에서 화면 끝에 닿기 전에 다 폈다)."""
    curl_to = curl_from if curl_to is None else curl_to
    mid = (BOTTOM + TOP) / 2
    return frames(curl_from, curl_to, seconds / 2, BOTTOM, mid) + frames(curl_to, curl_to, seconds / 2, mid, TOP)


def gone(seconds):
    return [[] for _ in range(max(1, int(round(seconds * FPS))))]


def run(seq, tracker=None, armed=True, scene=None):
    """scene 을 주면 매 프레임 같은 화면 상태를 넣는다 (안 주면 박스 유무를 안 보는 경우)."""
    tracker = tracker or ReleaseTracker()
    tracker.set_armed(armed)
    events = []
    for i, hands in enumerate(seq):
        e = tracker.update(i * STEP, hands, scene)
        if e is not None:
            events.append(e)
    return events, tracker


def kinds(events):
    return [(e.event, e.reason) for e in events]


HANDED = (KitEventType.HANDED_OVER, CancelReason.NONE)
TAKEN = (KitEventType.CANCELLED, CancelReason.OUT_OF_ZONE)
TIMEOUT = (KitEventType.CANCELLED, CancelReason.TIMEOUT)
NO_OBJECT = (KitEventType.CANCELLED, CancelReason.NO_OBJECT)

DECK_FULL = SceneObservation(box_on_limo_deck=True)
DECK_EMPTY = SceneObservation(box_on_limo_deck=False)


def 놓고_빠짐():
    """쥐고 내려와 1초 머물다 펴고, 편 채로 올라가 나간다."""
    return down(GRIP) + frames(GRIP, seconds=1.0) + up(GRIP, OPEN) + gone(0.6)


def 집어_감():
    """편 손으로 내려와 1초 머물며 쥐고, 쥔 채로 올라가 나간다."""
    return down(OPEN) + frames(OPEN, seconds=0.3) + frames(OPEN, GRIP, 0.3) + frames(GRIP, seconds=0.4) \
        + up(GRIP, GRIP + 0.1) + gone(0.6)


# ---- 굽힘 값 ----

def test_finger_curl_은_관절_각도를_따른다():
    assert finger_curl(make_hand(0.0).world) < 0.01
    assert finger_curl(make_hand(GRIP).world) == pytest.approx(GRIP, abs=0.01)


def test_finger_curl_은_손_크기와_회전에_흔들리지_않는다():
    w = make_hand(0.3).world
    a = np.deg2rad(40)
    rot = np.array([[np.cos(a), -np.sin(a), 0], [np.sin(a), np.cos(a), 0], [0, 0, 1]])
    assert finger_curl(1.7 * w @ rot.T) == pytest.approx(finger_curl(w), abs=1e-6)


# ---- 놓기 / 가져가기 ----

def test_쥐고_와서_펴며_빠지면_HANDED_OVER():
    events, tracker = run(놓고_빠짐())
    assert kinds(events) == [HANDED]
    assert tracker.state is ReleaseState.IDLE


def test_판정은_손이_나간_뒤에_나온다():
    events, _ = run(놓고_빠짐())
    leave = (len(놓고_빠짐()) - int(0.6 * FPS)) * STEP
    assert leave < events[0].stamp <= leave + ReleaseConfig().lost_grace_seconds + 2 * STEP


def test_내려놓는_도중_꽉_쥐어도_놓기다():
    """실카메라: 박스를 내려놓으며 굽힘이 0.28 → 0.35 로 올랐다가, 빠지면서 0.09 로 폈다."""
    seq = down(0.28, 0.35) + frames(0.35, 0.26, 0.3) + frames(0.26, seconds=0.7) + up(0.26, 0.09) + gone(0.6)
    events, _ = run(seq)
    assert kinds(events) == [HANDED]


def test_편_뒤_빠지는_동안_다시_굽어도_놓기다():
    """실카메라: 놓고 손을 빼는 동안 힘이 풀려 굽힘이 0.16 → 0.29 로 다시 올랐다."""
    # 들어 올리기 시작하며 편다 (높이 0.52 → 0.47 사이에서 0.25 → 0.16)
    seq = down(GRIP) + frames(GRIP, seconds=1.0) + frames(GRIP, 0.16, 0.3, BOTTOM, BOTTOM - 0.08) \
        + frames(0.16, 0.29, 0.4, BOTTOM - 0.08, TOP) + gone(0.6)
    events, _ = run(seq)
    assert kinds(events) == [HANDED]


def test_편_손으로_와서_쥐고_가면_가져간_것():
    events, _ = run(집어_감())
    assert kinds(events) == [TAKEN]


def test_LIMO_위에서는_그대로고_들어_올리며_쥐어도_가져간_것():
    """실카메라: LIMO 위 0.25, 들어 올리며 박스 무게에 0.38 까지 쥐었다."""
    seq = down(0.27, GRIP) + frames(GRIP, seconds=1.0) + up(GRIP, 0.38) + gone(0.6)
    events, _ = run(seq)
    assert kinds(events) == [TAKEN]


def test_굽힘_크기가_달라도_앞뒤_차이만_보면_된다():
    for grip in (0.32, 0.23):
        seq = down(grip) + frames(grip, seconds=1.0) + up(grip, grip - 0.1) + gone(0.6)
        events, _ = run(seq)
        assert kinds(events) == [HANDED], grip


def test_잠깐_가려져도_나간_것으로_보지_않는다():
    seq = down(GRIP) + frames(GRIP, seconds=0.5) + gone(0.2) + frames(GRIP, seconds=0.5) + up(GRIP, OPEN) + gone(0.6)
    events, _ = run(seq)
    assert kinds(events) == [HANDED]


def test_들어오고_나가는_가장자리_값은_버린다():
    seq = frames(0.05, seconds=0.1, y_from=TOP) + down(GRIP) + frames(GRIP, seconds=1.0) + up(GRIP) \
        + frames(0.05, seconds=0.1, y_from=TOP) + gone(0.6)
    events, _ = run(seq)
    assert events == []


# ---- 아무 일도 없어야 하는 경우 ----

def test_그대로_지나가면_아무것도_없다():
    for curl in (GRIP, OPEN):
        events, _ = run(down(curl) + frames(curl, seconds=1.0) + up(curl) + gone(0.6))
        assert events == [], curl


def test_떨림으로는_판정이_나오지_않는다():
    rng = np.random.default_rng(0)
    seq = [[make_hand(GRIP, rng, noise=0.002, y=y)] for y in np.r_[np.linspace(TOP, BOTTOM, 20),
                                                                    [BOTTOM] * 40, np.linspace(BOTTOM, TOP, 20)]]
    events, _ = run(seq + gone(0.6))
    assert events == []


def test_떨림이_있어도_놓기는_잡힌다():
    rng = np.random.default_rng(1)
    ys = np.r_[np.linspace(TOP, BOTTOM, 20), [BOTTOM] * 30, np.linspace(BOTTOM, TOP, 20)]
    curls = np.r_[[GRIP] * 50, np.linspace(GRIP, OPEN, 10), [OPEN] * 10]
    seq = [[make_hand(c, rng, noise=0.002, y=y)] for c, y in zip(curls, ys)] + gone(0.6)
    events, _ = run(seq)
    assert kinds(events) == [HANDED]


def test_제한_시간을_넘기면_TIMEOUT_한_번():
    seq = down(GRIP) + frames(GRIP, seconds=11.0) + up(GRIP, OPEN) + gone(0.6)
    events, tracker = run(seq)
    assert kinds(events) == [TIMEOUT]
    assert tracker.state is ReleaseState.IDLE


def test_KIT_READY_가_아니면_보지_않는다():
    events, tracker = run(놓고_빠짐(), armed=False)
    assert events == []
    assert tracker.state is ReleaseState.IDLE


# ---- 방문 ----

def test_손을_뺐다가_다시_오면_다시_센다():
    events, _ = run(놓고_빠짐() + 집어_감() + 놓고_빠짐())
    assert kinds(events) == [HANDED, TAKEN, HANDED]


def test_손이_둘이면_큰_손을_본다():
    big = 놓고_빠짐()[:-int(0.6 * FPS)]
    seq = [[make_hand(GRIP, size=0.2), b[0]] for b in big] + gone(0.6)
    events, _ = run(seq)
    assert kinds(events) == [HANDED]


def test_판정_전에_미리_볼_수_있다():
    tracker = ReleaseTracker()
    tracker.set_armed(True)
    for i, hands in enumerate(놓고_빠짐()[:-int(0.6 * FPS)]):
        tracker.update(i * STEP, hands)
    assert tracker.guess()[0] is Verdict.PLACED


def test_확정된_판정은_다음_판정까지_남는다():
    tracker = ReleaseTracker()
    tracker.set_armed(True)
    seq = 놓고_빠짐() + gone(1.0)
    for i, hands in enumerate(seq):
        tracker.update(i * STEP, hands)
    assert tracker.state is ReleaseState.IDLE
    assert tracker.last[0] is Verdict.PLACED
    for j, hands in enumerate(집어_감()):
        tracker.update((len(seq) + j) * STEP, hands)
    assert tracker.last[0] is Verdict.TAKEN


def test_KIT_READY_를_다시_켜면_지난_판정은_지운다():
    tracker = ReleaseTracker()
    tracker.set_armed(True)
    for i, hands in enumerate(놓고_빠짐()):
        tracker.update(i * STEP, hands)
    tracker.set_armed(False)
    assert tracker.last is None


def test_로그_값으로_바로_돌려_볼_수_있다():
    """실카메라 로그 1회 (놓기) 를 줄여 옮긴 것."""
    tracker = ReleaseTracker(ReleaseConfig(smoothing=1.0))
    tracker.set_armed(True)
    rows = [(0.25, 0.3)] * 10 + [(0.26, 0.6)] * 30 + [(0.20, 0.5), (0.12, 0.4), (0.09, 0.3), (0.10, 0.2)] * 3 \
        + [(None, None)] * 20
    events = [e for i, (c, y) in enumerate(rows) if (e := tracker.update_curl(i * STEP, c, y))]
    assert kinds(events) == [HANDED]


def test_judge_는_내용도_알려준다():
    samples = [(i * STEP, c, y) for i, (c, y) in enumerate([(0.10, 0.3)] * 15 + [(0.25, 0.6)] * 30 + [(0.3, 0.3)] * 15)]
    verdict, info = judge(samples, ReleaseConfig())
    assert verdict is Verdict.TAKEN
    assert info["base"] == pytest.approx(0.25)
    assert info["approach"] == pytest.approx(0.10)


def test_실카메라_로그에서_잰_폭_안에_기본_임계값이_있다():
    """2026-11-20 에 로그 10회를 판정 코드로 다시 돌려 보니, 제일 얇게 통과한 회차의 앞뒤 차이가
    0.078, 판정이 안 난 회차의 가장 큰 차이가 0.028 이었다. 기본 임계값은 그 사이여야 한다.
    위로 넘으면 진짜 동작을 놓치고, 아래로 내려가면 그냥 지나간 손까지 판정한다.
    """
    base, cfg = 0.26, ReleaseConfig()
    visit = lambda approach, leave: [
        (i * STEP, c, y) for i, (c, y)
        in enumerate([(approach, 0.3)] * 15 + [(base, 0.6)] * 30 + [(leave, 0.3)] * 15)]
    assert judge(visit(base, base - 0.078), cfg)[0] is Verdict.PLACED
    assert judge(visit(base - 0.028, base - 0.028), cfg)[0] is Verdict.PASSED


# ---- 적재함 박스 유무 거부권 (M1) ----

def test_적재함에_박스가_없으면_놓기는_전달이_아니다():
    """빈손으로 주먹을 쥐고 내려와 펴며 빠지면 손 움직임은 '놓았다'와 똑같이 보인다.
    적재함이 비어 있으면 HANDED_OVER 가 나올 길 자체가 없다 — M1 을 구조로 막는 지점이다.
    """
    events, _ = run(놓고_빠짐(), scene=DECK_EMPTY)
    assert kinds(events) == [NO_OBJECT]


def test_적재함에_박스가_있으면_그대로_전달이다():
    events, _ = run(놓고_빠짐(), scene=DECK_FULL)
    assert kinds(events) == [HANDED]


def test_박스_유무를_안_주면_손_움직임만으로_판정한다():
    """연결하지 않으면 거부권이 없다. 그 경우 M1 이 보장되지 않는다는 것을 이 시험이 드러낸다."""
    events, tracker = run(놓고_빠짐())
    assert kinds(events) == [HANDED]
    assert tracker.box_on_deck is None


def test_박스가_보여도_지나간_손은_전달이_아니다():
    """거부권은 막기만 한다. 박스가 보인다고 '놓았다'가 아닌 것을 전달로 올리지는 않는다."""
    events, _ = run(down(GRIP) + frames(GRIP, seconds=1.0) + up(GRIP) + gone(0.6), scene=DECK_FULL)
    assert events == []


def test_가져감은_박스가_있어도_취소다():
    """막아야 하는 것은 빈 LIMO 출발뿐이라, 가져감에는 거부권을 걸지 않았다."""
    events, _ = run(집어_감(), scene=DECK_FULL)
    assert kinds(events) == [TAKEN]


def test_KIT_READY_를_다시_켜면_지난_박스_판단은_버린다():
    """지난 LIMO 에 박스가 있었다는 판단이 다음 LIMO 의 전달을 허락하면 안 된다."""
    tracker = ReleaseTracker()
    tracker.set_armed(True)
    tracker.update_curl(0.0, GRIP, BOTTOM, DECK_FULL)
    assert tracker.box_on_deck is True
    tracker.set_armed(False)
    tracker.set_armed(True)
    assert tracker.box_on_deck is None


# ---- 설정 ----

@pytest.mark.parametrize("kwargs", [
    dict(change_delta=0.0), dict(change_delta=0.5), dict(timeout_seconds=0.2), dict(bottom_band=0.0),
    dict(smoothing=0.0), dict(lost_grace_seconds=-1), dict(settle_seconds=-1),
])
def test_잘못된_설정은_거부한다(kwargs):
    with pytest.raises(ValueError):
        ReleaseConfig(**kwargs)
