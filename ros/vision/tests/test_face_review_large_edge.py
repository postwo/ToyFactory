"""2026-12-04 저녁: 스타푸르트 rz -19.3 은 민무늬 면이 앞인데 재료가 29.7° 틀어져 무늬로 판단되었고,
다른 쪽(rz -109.3, 무늬)과 함께 (pattern, pattern) 으로 멈췄다. 앞 테두리 차이가 15° 넘는 사진은 그만큼 돌려 다시 찍어 판단한다."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "kitting"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import run_kitting as R  # noqa: E402
import run_result as RR  # noqa: E402


def prepare(monkeypatch, views, unreachable=()):
    """views: 확인 rz(반올림) → (앞 테두리 차이, 정면 판단). 부른 rz 목록과 잡은 yaw 를 돌려준다."""
    calls, grasp = [], []

    def fake_orient(item, cx, cy, rz):
        r = -109.3 if rz is None else round(R.wrap(rz), 1)
        calls.append(r)
        if r in unreachable:
            raise R.Stop("닿지 않음", "UNREACHABLE")
        return r, views[r][0], f"photo{r}"
    monkeypatch.setenv("FR5_HOVER_CHECK", "0")
    monkeypatch.setattr(R, "stream", lambda *a, **k: (0, RR.line({"ok": True, "mode": "plan", "xy": [722.2, 81.6]})))
    monkeypatch.setattr(R, "orient", fake_orient)
    monkeypatch.setattr(R, "face", lambda item, photo, rz: views[round(rz, 1)][1])
    monkeypatch.setattr(R, "move_to", lambda *a, **k: None)
    monkeypatch.setattr(R.runlog, "event", lambda *a, **k: None)
    monkeypatch.setattr(R.runlog, "vision", lambda *a, **k: None)
    monkeypatch.setattr(R.P, "tray_pick_offset", lambda: (0.0, 0.0))

    def fake_tool(args, what, step, slot=None):
        if args[0] == "tray_pick_tool":
            grasp.append([a for a in args if a.startswith("--yaw=")][0])
        return "집기 성공"
    monkeypatch.setattr(R, "tool", fake_tool)
    return calls, grasp


def test_large_edge_view_is_rechecked_after_turning(monkeypatch):
    views = {-109.3: (5.0, "pattern"), -19.3: (-29.7, "pattern"), -49.0: (1.0, "plain")}
    calls, grasp = prepare(monkeypatch, views)
    R.pick_flat("starfruit")
    assert calls == [-109.3, -19.3, -49.0]          # 29.7° 틀어진 쪽은 돌려서 다시 찍었다
    assert grasp == ["--yaw=-49.00"]


def test_small_edge_offset_is_not_rechecked(monkeypatch):
    views = {-109.3: (5.0, "pattern"), -19.3: (-8.0, "plain"), -27.3: (0.5, "plain")}
    calls, grasp = prepare(monkeypatch, views)
    R.pick_flat("starfruit")
    assert calls[:2] == [-109.3, -19.3] and -49.0 not in calls   # 15° 안이면 그대로 판단 (각도는 뒤에서 고친다)


def test_unreachable_recheck_keeps_first_verdict(monkeypatch):
    views = {-109.3: (5.0, "pattern"), -19.3: (-29.7, "pattern")}
    prepare(monkeypatch, views, unreachable=(-49.0,))
    monkeypatch.setattr(R.FC, "star_pick_plain", lambda a, b: None)   # 12-04 실제 두 사진도 비교 규칙으로 못 정했다
    with pytest.raises(R.Stop) as e:
        R.pick_flat("starfruit")
    assert e.value.code == "FACE_UNDECIDED"          # 다시 못 찍으면 예전처럼 멈춘다 (틀리게 잡지 않는다)
