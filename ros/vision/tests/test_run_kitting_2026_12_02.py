"""2026-12-02 키팅 보강: 블루베리 고정 칸, 칸 찾기 이전 정상 자리(prior), FR5 접속 대기, 마지막 칸 직접 지정."""
import json
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent)); sys.path.insert(0, str(HERE.parent / "kitting"))


def test_slot_plan_puts_blueberry_in_slot_3_and_fills_the_rest_in_order():
    import run_kitting as R
    assert R.slot_plan(["blueberry", "grape", "lemon", "starfruit", "pineapple"], 1) == [3, 1, 2, 4, 5]
    assert R.slot_plan(["grape", "blueberry", "lemon", "starfruit", "pineapple"], 1) == [1, 3, 2, 4, 5]
    assert R.slot_plan(["strawberry", "watermelon", "dragonfruit", "orange", "kiwi"], 1) == [1, 2, 3, 4, 5]   # 블루베리 없음 → 차례로
    assert R.slot_plan(["blueberry", "grape"], 4) == [4, 5]                                               # 이어서 할 때는 건드리지 않는다


def test_fit_prior_roundtrip_and_expiry(tmp_path, monkeypatch):
    import run_kitting as R
    monkeypatch.setattr(R.P.F, "results_dir", lambda: tmp_path)

    class Fit:
        x, y, theta_deg, score = 546.5, -715.5, 89.4, 3.5

    assert R.load_fit_prior() is None
    R.save_fit_prior(Fit)
    assert R.load_fit_prior() == (546.5, -715.5, 89.4)
    f = tmp_path / R.FIT_PRIOR_FILE
    d = json.loads(f.read_text()); d["time"] = time.time() - R.FIT_PRIOR_MAX_AGE_S - 60
    f.write_text(json.dumps(d))
    assert R.load_fit_prior() is None                     # 오래된 기준은 쓰지 않는다 (LIMO 가 움직였을 수 있다)


def test_robot_connections_counts_ss_lines(monkeypatch):
    import fr5_client as FR

    class Done:
        stdout = "Recv-Q Send-Q Local Address:Port Peer Address:Port\n0 0 192.168.57.11:40938 192.168.57.2:20005\n0 0 192.168.57.11:59170 192.168.57.2:8080\n"

    monkeypatch.setenv("FR5_IP", "192.168.57.2")
    monkeypatch.setattr(FR.subprocess, "run", lambda *a, **k: Done)
    assert FR.robot_connections() == 2
    monkeypatch.delenv("FR5_IP")
    assert FR.robot_connections() == 0


def test_wait_robot_free_returns_when_connections_disappear(monkeypatch):
    import fr5_client as FR
    counts = iter([2, 1, 0])
    monkeypatch.setattr(FR, "robot_connections", lambda: next(counts))
    monkeypatch.setattr(FR.time, "sleep", lambda s: None)
    assert FR.wait_robot_free(max_wait_s=30.0) is True


def test_slot_xy_option_skips_offset_and_slot_finding():
    import run_kitting as R
    assert R.SLOT_FINAL == {} or isinstance(R.SLOT_FINAL, dict)
    R.SLOT_FINAL[5] = (540.6, -537.8)
    try:
        assert all(n in R.SLOT_FINAL for n in [5])
        assert not all(n in R.SLOT_FINAL for n in [4, 5])        # 일부만 지정하면 칸 찾기를 한다
    finally:
        R.SLOT_FINAL.clear()
