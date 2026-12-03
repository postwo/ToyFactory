"""fr5_client: 접속은 무조건 상주 서버로, 끊으라고 할 때까지 유지 (2026-12-03 사용자 결정). 로봇·서버 없이."""
import fcntl
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "kitting"))

import fr5_client as FR  # noqa: E402


@pytest.fixture(autouse=True)
def isolated_socket(monkeypatch, tmp_path):
    monkeypatch.setenv("FR5_SERVER_SOCK", str(tmp_path / "fr5.sock"))
    monkeypatch.setenv("FR5_SERVER_LOG", str(tmp_path / "fr5.log"))
    monkeypatch.delenv("FR5_NO_SERVER", raising=False)


def test_server_is_alive_only_while_someone_holds_the_lock_file(tmp_path):
    assert FR.server_alive() is False                       # 잠금 파일도 없음
    fd = os.open(str(tmp_path / "fr5.sock.lock"), os.O_RDWR | os.O_CREAT)
    try:
        assert FR.server_alive() is False                   # 파일만 있고 아무도 안 잡음 (죽은 서버)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)      # 서버가 잡은 것처럼
        assert FR.server_alive() is True
        assert FR.state() == "starting"                     # 잠금은 있는데 소켓이 아직 없음
    finally:
        os.close(fd)
    assert FR.server_alive() is False


def test_server_tool_is_not_run_directly_when_the_server_cannot_start(monkeypatch):
    """서버를 못 켜면 도구를 따로 실행해 직접 접속하지 않는다 (12-02 처럼 중간에 끊기는 방식으로 돌지 않게)."""
    monkeypatch.setattr(FR, "ensure_server", lambda: (False, "접속 실패"))
    called = []
    monkeypatch.setattr(FR.subprocess, "run", lambda *a, **k: called.append(a))
    r = FR.run(["pose_tool", "show"])
    assert r.returncode != 0 and "FR5_SERVER_DOWN" in r.stdout and called == []


def test_server_tool_goes_to_the_server(monkeypatch):
    monkeypatch.setattr(FR, "ensure_server", lambda: (True, ""))
    sent = []
    monkeypatch.setattr(FR, "_send", lambda sock, args, env, timeout: sent.append(args) or FR.Result(0, "ok"))
    assert FR.run(["nudge_tool", "to", "--ax=1"]).stdout == "ok" and sent == [["nudge_tool", "to", "--ax=1"]]


def test_other_tools_run_directly_and_borrow_the_connection_themselves(monkeypatch):
    """skewer_tool 등은 서버에 없다: 따로 실행하고, 접속은 그 도구의 RobotSession 이 서버에서 넘겨받는다."""
    monkeypatch.setattr(FR, "ensure_server", lambda: pytest.fail("서버 도구가 아니면 서버를 켜지 않는다"))

    class Done:
        returncode, stdout, stderr = 0, "done", ""
    monkeypatch.setattr(FR.subprocess, "run", lambda *a, **k: Done)
    assert FR.run(["skewer_tool", "show"]).stdout == "done"


def test_no_server_switch_runs_tools_directly(monkeypatch):
    monkeypatch.setenv("FR5_NO_SERVER", "1")
    monkeypatch.setattr(FR, "ensure_server", lambda: pytest.fail("FR5_NO_SERVER=1 이면 서버를 쓰지 않는다"))

    class Done:
        returncode, stdout, stderr = 0, "direct", ""
    monkeypatch.setattr(FR.subprocess, "run", lambda *a, **k: Done)
    assert FR.run(["pose_tool", "show"]).stdout == "direct"


def test_run_end_keeps_the_connection(monkeypatch):
    """실행(run_kitting 등)이 끝날 때 Server.stop 은 서버를 끄지 않는다. 끊기는 stop_server 로만."""
    monkeypatch.setattr(FR, "_send", lambda *a, **k: pytest.fail("stop 이 서버에 __quit 를 보내면 안 된다"))
    FR.Server().stop()


def test_cli_status_reports_off_without_a_server(capsys):
    assert FR.main(["fr5_client.py", "status"]) == 0
    assert "FR5 서버: off" in capsys.readouterr().out


def test_while_a_teammate_tool_borrows_the_connection_nothing_starts_a_server(monkeypatch, tmp_path):
    """서버가 접속을 skewer_tool 등에 넘겨주고 끝난 동안(표시 파일의 pid 가 살아 있음)은 서버를 켜지 않고 FR5_BUSY 로 멈춘다."""
    (tmp_path / "fr5.sock.lent").write_text(f"{os.getpid()} skewer_tool\n")
    monkeypatch.setattr(FR.subprocess, "Popen", lambda *a, **k: pytest.fail("빌려 간 동안 서버를 켜면 안 된다"))
    ok, why = FR.ensure_server()
    assert not ok and "FR5_BUSY" in why and "skewer_tool" in why
    r = FR.run(["pose_tool", "show"])
    assert "FR5_BUSY" in r.stdout and "FR5_SERVER_DOWN" not in r.stdout
    assert FR.state() == f"lent skewer_tool {os.getpid()}"


def test_a_borrow_mark_left_by_a_dead_tool_is_ignored(tmp_path):
    (tmp_path / "fr5.sock.lent").write_text("999999999 skewer_tool\n")   # 그런 프로세스 없음 (돌려주지 않고 죽음)
    assert FR.lent_owner() is None and FR.state() == "off"
