"""전달 추적 규칙 (계획안 4장 '전달 감지 규칙', 9장 '전달')."""
from kit_transfer import (CancelReason, HandObservation, KitEventType,
                          SceneObservation, TransferConfig, TransferState,
                          TransferTracker)
from kit_synthetic import (BETWEEN, KIT_CENTER, LIMO_CENTER, OUTSIDE, ZONES,
                       empty, hold, move, run)


def 정상_전달():
    return hold(KIT_CENTER, 0.8) + move(KIT_CENTER, LIMO_CENTER, 1.0) + \
        hold(LIMO_CENTER, 0.2) + hold(LIMO_CENTER, 0.5, holding=False)


def test_정상_전달이면_HANDED_OVER():
    events, _ = run(정상_전달())
    assert [e.event for e in events] == [KitEventType.HANDED_OVER]
    assert events[0].reason is CancelReason.NONE


def test_쥐는_시간이_모자라면_아무_일도_없다():
    # 0.5초를 못 채우고 놓으면 집은 것으로 보지 않는다. 취소 이벤트도 내지 않는다
    events, tracker = run(hold(KIT_CENTER, 0.3) + hold(KIT_CENTER, 0.5, holding=False))
    assert events == []
    assert tracker.state is TransferState.IDLE


def test_구역_밖에_놓으면_OUT_OF_ZONE():
    frames = hold(KIT_CENTER, 0.8) + move(KIT_CENTER, OUTSIDE, 0.5) + \
        hold(OUTSIDE, 0.5, holding=False)
    events, _ = run(frames)
    assert [(e.event, e.reason) for e in events] == \
        [(KitEventType.CANCELLED, CancelReason.OUT_OF_ZONE)]


def test_두_구역_사이에_놓아도_OUT_OF_ZONE():
    frames = hold(KIT_CENTER, 0.8) + move(KIT_CENTER, BETWEEN, 0.5) + \
        hold(BETWEEN, 0.5, holding=False)
    events, _ = run(frames)
    assert events[0].reason is CancelReason.OUT_OF_ZONE


def test_제한_시간을_넘기면_TIMEOUT():
    frames = hold(KIT_CENTER, 0.8) + hold(KIT_CENTER, 6.0)
    events, _ = run(frames)
    assert [(e.event, e.reason) for e in events] == \
        [(KitEventType.CANCELLED, CancelReason.TIMEOUT)]


def test_빈손이면_NO_OBJECT():
    # 손은 쥔 모양으로 보였는데 박스가 키트박스 구역에 그대로 있다
    events, _ = run(정상_전달(), scene=SceneObservation(box_in_kit_zone=True))
    assert [(e.event, e.reason) for e in events] == \
        [(KitEventType.CANCELLED, CancelReason.NO_OBJECT)]


def test_KIT_READY_가_아니면_아무것도_보지_않는다():
    events, tracker = run(정상_전달(), armed=False)
    assert events == []
    assert tracker.state is TransferState.IDLE


def test_도중에_꺼지면_진행하던_것이_사라진다():
    tracker = TransferTracker(ZONES)
    tracker.set_armed(True)
    run(hold(KIT_CENTER, 0.8), tracker=tracker)
    assert tracker.state is TransferState.CARRYING
    tracker.set_armed(False)
    assert tracker.state is TransferState.IDLE


def test_한두_프레임_끊긴_것은_놓은_것이_아니다():
    frames = hold(KIT_CENTER, 0.8) + move(KIT_CENTER, LIMO_CENTER, 0.6) + \
        empty(0.1) + hold(LIMO_CENTER, 0.3) + hold(LIMO_CENTER, 0.5, holding=False)
    events, _ = run(frames)
    assert [e.event for e in events] == [KitEventType.HANDED_OVER]


def test_손이_둘이면_큰_쪽을_쓴다():
    # 작은 손은 구역 밖에서 쥔 척하고, 큰 손이 실제로 옮긴다
    def two(pos, seconds, holding=True):
        out = []
        for frame in hold(pos, seconds, holding):
            big = frame[0]
            small = HandObservation(OUTSIDE[0], OUTSIDE[1], True, size=0.3)
            out.append([small, HandObservation(big.x, big.y, big.holding, size=2.0)])
        return out

    frames = two(KIT_CENTER, 0.8) + two(LIMO_CENTER, 0.3) + two(LIMO_CENTER, 0.5, holding=False)
    events, _ = run(frames)
    assert [e.event for e in events] == [KitEventType.HANDED_OVER]


def test_한_번_끝나면_다음_전달을_다시_받는다():
    tracker = TransferTracker(ZONES)
    first, _ = run(정상_전달(), tracker=tracker)
    second, _ = run(정상_전달(), tracker=tracker)
    assert [e.event for e in first] == [KitEventType.HANDED_OVER]
    assert [e.event for e in second] == [KitEventType.HANDED_OVER]


def test_설정이_말이_안_되면_거부한다():
    import pytest
    with pytest.raises(ValueError):
        TransferConfig(grip_hold_seconds=6.0, transfer_timeout_seconds=5.0)
    with pytest.raises(ValueError):
        TransferConfig(grip_hold_seconds=-1.0)


def test_이벤트_문자열이_읽을_만하다():
    events, _ = run(정상_전달())
    assert str(events[0]) == "HANDED_OVER"
    cancelled, _ = run(정상_전달(), scene=SceneObservation(box_in_kit_zone=True))
    assert str(cancelled[0]) == "CANCELLED(NO_OBJECT)"
