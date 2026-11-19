"""전달 추적 규칙.

판정 기준이 '손 모양'에서 '박스 유무'로 뒤집혔다 (tracker.py 머리말 참고).
그래서 이 파일의 시험은 거의 전부 손 움직임과 박스 유무를 짝지어 준다.
"""
from kit_transfer import (CancelReason, HandObservation, KitEventType,
                          SceneObservation, TransferConfig, TransferState,
                          TransferTracker)
from kit_synthetic import (BETWEEN, BOX_GONE, BOX_THERE, KIT_CENTER,
                           LIMO_CENTER, OUTSIDE, ZONES, boxes, empty, hold,
                           move, run)


# 손은 KIT_CENTER 에서 LIMO_CENTER 로 1초 직선 이동할 때 11번째 프레임에 키트박스 구역을 벗어난다.
LEAVE_FRAME = 11


def 정상_전달(holding=True, lag_frames=8):
    """집으러 들어왔다가 박스가 없어지고, 적재 구역에서 손을 떼는 한 판.

    lag_frames: 손이 키트박스 구역을 나간 뒤 박스 유무가 따라오기까지의 프레임 수.
    BoxPresence 는 손이 구역을 가리는 동안 판단을 멈추고 바뀔 때 confirm_frames 만큼
    확인하므로, 실제로도 박스 유무는 손보다 늦게 따라온다.
    """
    reach = hold(KIT_CENTER, 0.5, holding=holding)
    leave = move(KIT_CENTER, LIMO_CENTER, 1.0, holding=holding)
    rest = hold(LIMO_CENTER, 0.2, holding=holding) + hold(LIMO_CENTER, 1.0, holding=False)
    tail = leave + rest
    cut = LEAVE_FRAME + lag_frames      # 박스 유무가 바뀜는 프레임
    scene = boxes((reach + tail[:cut], True), (tail[cut:], False))
    return reach + tail, scene


# ---- 집었는지는 박스가 정한다 ----

def test_정상_전달이면_HANDED_OVER():
    frames, scene = 정상_전달()
    events, _ = run(frames, scene=scene)
    assert [e.event for e in events] == [KitEventType.HANDED_OVER]
    assert events[0].reason is CancelReason.NONE


def test_박스가_그대로면_전달이_성립하지_않는다():
    """M1 의 '빈손을 박스 든 손으로 오인 0회'가 확률이 아니라 구조로 막히는 자리.

    손은 처음부터 끝까지 쥔 모양으로 보이고 동작도 정상 전달과 똑같다.
    박스가 키트박스 구역을 떠나지 않았다는 것 하나로 HANDED_OVER 가 막힌다.
    """
    frames, _ = 정상_전달()
    events, _ = run(frames, scene=BOX_THERE)
    assert [(e.event, e.reason) for e in events] == \
        [(KitEventType.CANCELLED, CancelReason.NO_OBJECT)]


def test_쥔_모양이_아니어도_박스가_없어지면_집은_것이다():
    """분류기가 박스 든 손을 끝내 못 알아봐도 전달은 성립한다.

    측정에서 박스 든 손 recall 이 0.08 까지 떨어진 묶음이 있었다.
    예전 설계는 이 경우 전달을 통째로 놓쳤다.
    """
    frames, scene = 정상_전달(holding=False)
    events, _ = run(frames, scene=scene)
    assert [e.event for e in events] == [KitEventType.HANDED_OVER]


def test_빈_구역에_손을_넣는_것은_전달의_시작이_아니다():
    frames, _ = 정상_전달()
    events, tracker = run(frames, scene=BOX_GONE)
    assert events == []
    assert tracker.state is TransferState.IDLE


def test_스쳐_지나가는_손은_집으러_온_것이_아니다():
    # 구역을 빠져나가는 동안도 구역 안이다. 머물러 있는 시간을 다 더해도
    # reach_hold_seconds(0.3) 에 미치도록 짧게 지나간다 (0.1 + 0.133 = 0.233초).
    reach = hold(KIT_CENTER, 0.1)
    carry = move(KIT_CENTER, LIMO_CENTER, 0.5) + hold(LIMO_CENTER, 1.0, holding=False)
    events, tracker = run(reach + carry, scene=boxes((reach, True), (carry, False)))
    assert events == []
    assert tracker.state is TransferState.IDLE


def test_박스_유무가_늦게_따라와도_집은_것으로_본다():
    # pickup_window_seconds(1.0) 안에 들어오면 그 손이 집어간 것이다
    frames, scene = 정상_전달(lag_frames=25)      # 나간 뒤 0.83초
    events, _ = run(frames, scene=scene)
    assert [e.event for e in events] == [KitEventType.HANDED_OVER]


def test_박스가_한참_뒤에_없어지면_그_손이_집은_것이_아니다():
    # 창을 넘기면 다른 이유로 박스가 없어진 것이다 (로봇이 가져갔거나 조명이 바뀜거나)
    frames, scene = 정상_전달(lag_frames=45)      # 나간 뒤 1.5초
    events, _ = run(frames, scene=scene)
    assert [(e.event, e.reason) for e in events] ==         [(KitEventType.CANCELLED, CancelReason.NO_OBJECT)]


def test_도로_갖다_놓으면_NO_OBJECT():
    reach = hold(KIT_CENTER, 0.5)
    out = move(KIT_CENTER, BETWEEN, 0.3)
    back = hold(BETWEEN, 0.3)
    events, _ = run(reach + out + back,
                    scene=boxes((reach, True), (out, False), (back, True)))
    assert [(e.event, e.reason) for e in events] == \
        [(KitEventType.CANCELLED, CancelReason.NO_OBJECT)]


# ---- 어디에 놓았는가 ----

def test_구역_밖에_놓으면_OUT_OF_ZONE():
    reach = hold(KIT_CENTER, 0.5)
    carry = move(KIT_CENTER, OUTSIDE, 0.5) + empty(1.0)
    events, _ = run(reach + carry, scene=boxes((reach, True), (carry, False)))
    assert [(e.event, e.reason) for e in events] == \
        [(KitEventType.CANCELLED, CancelReason.OUT_OF_ZONE)]


def test_두_구역_사이에_놓아도_OUT_OF_ZONE():
    reach = hold(KIT_CENTER, 0.5)
    carry = move(KIT_CENTER, BETWEEN, 0.5) + empty(1.0)
    events, _ = run(reach + carry, scene=boxes((reach, True), (carry, False)))
    assert events[0].reason is CancelReason.OUT_OF_ZONE


def test_제한_시간을_넘기면_TIMEOUT():
    reach = hold(KIT_CENTER, 0.5)
    carry = move(KIT_CENTER, BETWEEN, 0.2) + hold(BETWEEN, 6.0)
    events, _ = run(reach + carry, scene=boxes((reach, True), (carry, False)))
    assert [(e.event, e.reason) for e in events] == \
        [(KitEventType.CANCELLED, CancelReason.TIMEOUT)]


# ---- 손이 끊기는 것 (옆에서 보는 구도의 상시 위험) ----

def test_한두_프레임_끊긴_것은_놓은_것이_아니다():
    reach = hold(KIT_CENTER, 0.5)
    carry = (move(KIT_CENTER, LIMO_CENTER, 0.6) + empty(0.1)
             + hold(LIMO_CENTER, 0.3) + hold(LIMO_CENTER, 1.0, holding=False))
    events, _ = run(reach + carry, scene=boxes((reach, True), (carry, False)))
    assert [e.event for e in events] == [KitEventType.HANDED_OVER]


def test_옮기는_도중_가려도_취소하지_않는다():
    """박스에 손이 가려 검출이 0.4초 끊겨도 전달은 이어진다 (lost_grace 0.6초)."""
    reach = hold(KIT_CENTER, 0.5)
    carry = (move(KIT_CENTER, BETWEEN, 0.2) + empty(0.4)
             + move(BETWEEN, LIMO_CENTER, 0.3) + hold(LIMO_CENTER, 1.0, holding=False))
    events, _ = run(reach + carry, scene=boxes((reach, True), (carry, False)))
    assert [e.event for e in events] == [KitEventType.HANDED_OVER]


def test_적재_구역에서_손을_빼_가면_쥔_모양이어도_전달이다():
    """분류기가 끝까지 '쥐었다'고 해도, 적재 구역에서 손이 빠지면 놓은 것이다."""
    reach = hold(KIT_CENTER, 0.5)
    carry = move(KIT_CENTER, LIMO_CENTER, 1.0) + hold(LIMO_CENTER, 0.3) + empty(1.0)
    events, _ = run(reach + carry, scene=boxes((reach, True), (carry, False)))
    assert [e.event for e in events] == [KitEventType.HANDED_OVER]


# ---- 그 밖 ----

def test_KIT_READY_가_아니면_아무것도_보지_않는다():
    frames, scene = 정상_전달()
    events, tracker = run(frames, scene=scene, armed=False)
    assert events == []
    assert tracker.state is TransferState.IDLE


def test_도중에_꺼지면_진행하던_것이_사라진다():
    tracker = TransferTracker(ZONES)
    tracker.set_armed(True)
    reach = hold(KIT_CENTER, 0.5)
    run(reach, scene=BOX_THERE, tracker=tracker)
    assert tracker.state is TransferState.REACHING
    tracker.set_armed(False)
    assert tracker.state is TransferState.IDLE


def test_손이_둘이면_큰_쪽을_쓴다():
    # 작은 손은 구역 밖에서 쥔 척하고, 큰 손이 실제로 옮긴다
    def two(pos, seconds, holding=True):
        out = []
        for frame in hold(pos, seconds, holding):
            big = frame[0]
            small = HandObservation(OUTSIDE[0], OUTSIDE[1], True, size=0.3)
            out.append([small, HandObservation(big.x, big.y, big.holding, size=2.0)])
        return out

    reach = two(KIT_CENTER, 0.5)
    carry = two(LIMO_CENTER, 0.3) + two(LIMO_CENTER, 1.0, holding=False)
    events, _ = run(reach + carry, scene=boxes((reach, True), (carry, False)))
    assert [e.event for e in events] == [KitEventType.HANDED_OVER]


def test_한_번_끝나면_다음_전달을_다시_받는다():
    tracker = TransferTracker(ZONES)
    frames, scene = 정상_전달()
    first, _ = run(frames, scene=scene, tracker=tracker)
    second, _ = run(frames, scene=scene, tracker=tracker)
    assert [e.event for e in first] == [KitEventType.HANDED_OVER]
    assert [e.event for e in second] == [KitEventType.HANDED_OVER]


def test_설정이_말이_안_되면_거부한다():
    import pytest
    with pytest.raises(ValueError):
        TransferConfig(reach_hold_seconds=6.0, transfer_timeout_seconds=5.0)
    with pytest.raises(ValueError):
        TransferConfig(reach_hold_seconds=-1.0)
    with pytest.raises(ValueError):
        TransferConfig(lost_grace_seconds=-1.0)


def test_모르는_상태에서는_전달을_확정하지_않는다():
    """SceneObservation 기본값은 '박스가 있다'. 박스 유무를 모르면 막는 쪽이다."""
    assert SceneObservation().box_in_kit_zone is True
    frames, _ = 정상_전달()
    events, _ = run(frames)       # scene 을 주지 않음
    assert all(e.event is KitEventType.CANCELLED for e in events)


def test_이벤트_문자열이_읽을_만하다():
    frames, scene = 정상_전달()
    events, _ = run(frames, scene=scene)
    assert str(events[0]) == "HANDED_OVER"
    cancelled, _ = run(frames, scene=BOX_THERE)
    assert str(cancelled[0]) == "CANCELLED(NO_OBJECT)"
