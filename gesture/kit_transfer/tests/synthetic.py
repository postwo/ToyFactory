"""합성 손 좌표. 카메라 없이 전달 동작을 만들어 낸다."""
from kit_transfer import HandObservation, SceneObservation, TransferTracker, Zones

FPS = 30.0
STEP = 1.0 / FPS

KIT_CENTER = (0.235, 0.75)    # 키트박스 구역 한가운데
LIMO_CENTER = (0.765, 0.75)   # LIMO 적재 구역 한가운데
BETWEEN = (0.50, 0.75)        # 두 구역 사이 빈 간격
OUTSIDE = (0.50, 0.15)        # 구역 밖 (화면 위쪽)

ZONES = Zones.from_dict({
    "zones": {
        "kit_box": {"label": "키트박스 구역", "x0": 0.05, "y0": 0.55, "x1": 0.42, "y1": 0.95},
        "limo_load": {"label": "LIMO 적재 구역", "x0": 0.58, "y0": 0.55, "x1": 0.95, "y1": 0.95},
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


def run(frames, scene=None, tracker=None, armed=True):
    """프레임 목록을 흘려 넣고 (이벤트 목록, 추적기) 를 돌려준다."""
    tracker = tracker or TransferTracker(ZONES)
    tracker.set_armed(armed)
    scene = scene if scene is not None else SceneObservation(box_in_kit_zone=False)
    events = []
    t = 0.0
    for hands in frames:
        ev = tracker.update(t, hands, scene)
        if ev is not None:
            events.append(ev)
        t += STEP
    return events, tracker
