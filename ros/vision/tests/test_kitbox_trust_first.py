"""2026-12-03 B: 박스가 그대로(초록 선이 같은 화면 자리)면 흔들린 맞춤 대신 처음 믿을 만했던 칸 자리를 쓴다."""
import json
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "kitting"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import run_kitting as R  # noqa: E402


def setup(tmp_path, monkeypatch, tape_now):
    monkeypatch.setattr(R.P.F, "results_dir", lambda: tmp_path)
    np.savez(tmp_path / "shot.npz", color=np.zeros((4, 4, 3), np.uint8))
    monkeypatch.setattr(R.K, "green_tape_candidates", lambda c: [tape_now] if tape_now else [])
    R.save_trusted([(1.0, 2.0)] * 5, (713.0, 1056.0))
    return tmp_path / "shot.npz"


def test_same_tape_uses_trusted_slots(tmp_path, monkeypatch):
    got = R.trusted_slots(setup(tmp_path, monkeypatch, (716.4, 1056.0)))
    assert got is not None and got[0][0] == (1.0, 2.0) and got[1] < 4


def test_moved_tape_or_no_tape_or_old_file_refuses(tmp_path, monkeypatch):
    assert R.trusted_slots(setup(tmp_path, monkeypatch, (735.0, 1070.0))) is None      # 12:45 LIMO 가 밀렸을 때 22, 14 px
    assert R.trusted_slots(setup(tmp_path, monkeypatch, None)) is None
    shot = setup(tmp_path, monkeypatch, (713.0, 1056.0))
    f = tmp_path / R.TRUSTED_FIT_FILE
    d = json.loads(f.read_text()); d["time"] = time.time() - R.TRUSTED_MAX_AGE_S - 1; f.write_text(json.dumps(d))
    assert R.trusted_slots(shot) is None
