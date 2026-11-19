"""합성 손 좌표와 박스 유무. 카메라 없이 전달 동작을 만들어 낸다.

추적기가 '집었다'를 박스 유무로 판단하므로, 전달을 만들려면 손 좌표만으로는 모자라고
박스가 언제 키트박스 구역을 떠났는지도 함께 줘야 한다. boxes() 가 그 타임라인을 만든다.
"""
from kit_transfer import HandObservation, SceneObservation, TransferTracker, Zones

FPS = 30.0
STEP = 1.0 / FPS

KIT_CENTER = (0.765, 0.75)    # 키트박스 구역 한가운데
LIMO_CENTER = (0.235, 0.75)   # LIMO 적재 구역 한가운데
BETWEEN = (0.50, 0.75)        # 두 구역 사이 빈 간격
OUTSIDE = (0.50, 0.15)        # 구역 밖 (화면 위쪽)

BOX_THERE = SceneObservation(box_in_kit_zone=True)
BOX_GONE = SceneObservation(box_in_kit_zone=False)

ZONES = Zones.from_dict({
    "zones": {
        "kit_box": {"label": "키트박스 구역", "x0": 0.58, "y0": 0.55, "x1": 0.95, "y1": 0.95},
        "limo_load": {"label": "LIMO 적재 구역", "x0": 0.05, "y0": 0.55, "x1": 0.42, "y1": 0.95},
    }
})


def hold(pos, seconds, holding=True, size=1.0):
    """한 자리에서 seconds 동안 머무는 프레임들을 만든다."""
    n = max(1, int(round(seconds * FPS)))
    return [[HandObservation(pos[0], pos[1], holding, size)] for _ in range(n)]


def move(a, b, seconds, holding=True):
    """a 에서 b 로 직선 이동."""
    n = max(1, int(round(seconds * FPS)))
    out = []
    for i in range(n):
        f = (i + 1) / n
        out.append([HandObservation(a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f, holding)])
    return out


def empty(seconds):
    """손이 안 보이는 프레임들."""
    n = max(1, int(round(seconds * FPS)))
    return [[] for _ in range(n)]


def boxes(*segments):
    """(프레임들, 박스가 있는가) 쌍을 프레임마다의 SceneObservation 목록으로 편다.

        reach = hold(KIT_CENTER, 0.5)
        carry = move(KIT_CENTER, LIMO_CENTER, 1.0)
        boxes((reach, True), (carry, False))    # 손이 나가면서 박스가 없어진다
    """
    out = []
    for frames, present in segments:
        out.extend([BOX_THERE if present else BOX_GONE] * len(frames))
    return out


def run(frames, scene=None, tracker=None, armed=True):
    """프레임 목록을 흘려 넣고 (이벤트 목록, 추적기) 를 돌려준다.

    scene 은 SceneObservation 하나(전체 구간 고정)이거나 프레임마다의 목록이다.
    목록이 프레임보다 짧으면 마지막 값을 유지한다. 기본값은 '박스가 있다' 로,
    이 상태만으로는 집었다고 확정되지 않으므로 전달이 성립하지 않는다.
    """
    tracker = tracker or TransferTracker(ZONES)
    tracker.set_armed(armed)
    if scene is None:
        scene = SceneObservation()
    events = []
    t = 0.0
    for i, hands in enumerate(frames):
        if isinstance(scene, SceneObservation):
            s = scene
        else:
            s = scene[min(i, len(scene) - 1)] if scene else SceneObservation()
        ev = tracker.update(t, hands, s)
        if ev is not None:
            events.append(ev)
        t += STEP
    return events, tracker
