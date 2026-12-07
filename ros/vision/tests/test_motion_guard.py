"""꼬챙이 단계의 대시보드 정지와 서버 주문 순서 (ROS·로봇 없이)."""
import sys
import time
from pathlib import Path

import pytest

VISION = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(VISION / "side_view"))
sys.path.insert(0, str(VISION / "kitting"))
sys.path.insert(0, str(VISION))

import motion_guard as MG  # noqa: E402
import robot as R  # noqa: E402
import server_order as SO  # noqa: E402
import skewer_run as run  # noqa: E402


class Watch:
    """EstopWatch 대신: press() 로 비상정지를 누른다."""

    def __init__(self, on_estop, latched=False):
        self.on_estop, self.latched, self.error = on_estop, latched, None
        self.triggered = type("E", (), {"is_set": lambda s: self.latched})()

    def start(self):
        if self.latched:
            self.on_estop()
        return True

    def wait_first(self, timeout_s):
        return True

    def close(self):
        pass


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in (MG.PATH_ENV, MG.OWNER_ENV, MG.SHARED_ENV):
        monkeypatch.delenv(name, raising=False)


def owner(tmp_path, commands=None, latched=False):
    made, hits, sent = [], [], []

    def factory(on_estop):
        made.append(Watch(on_estop, latched))
        return made[-1]

    receive = None if commands is None else (lambda t: [commands.pop(0)] if commands and t else (time.sleep(t), [])[1])
    guard = MG.attach(tmp_path / "pause", receive, sent.append, lambda: hits.append(1), factory)
    return guard, made[0], hits, sent


def wait_until(check, limit=2.0):
    end = time.monotonic() + limit
    while not check():
        assert time.monotonic() < end
        time.sleep(0.02)


def test_pause_blocks_gate_until_resume(tmp_path):
    commands = []
    guard, _, _, sent = owner(tmp_path, commands)
    commands.append("PAUSE")
    wait_until(lambda: "OPERATOR_PAUSE" in sent)
    waited = []
    MG.gate(sleep=lambda s: (waited.append(s), commands.append("RESUME"), time.sleep(0.3)))
    assert waited and sent == ["OPERATOR_PAUSE", "OPERATOR_RESUME"]
    guard.close()
    assert not MG.active()


def test_estop_stops_gate_and_interrupts_only_without_child(tmp_path):
    guard, watch, hits, _ = owner(tmp_path)
    with MG.child_running():
        watch.on_estop()
    assert hits == [] and MG.stopped()
    with pytest.raises(MG.Stopped):
        MG.gate()
    watch.on_estop()
    assert hits == [1]
    guard.close()


def test_latched_estop_refuses_to_start(tmp_path):
    with pytest.raises(MG.Stopped):
        owner(tmp_path, latched=True)
    assert not MG.active()


def test_child_follows_parent_file(tmp_path):
    parent, watch, _, _ = owner(tmp_path)
    hits = []
    child = MG.attach(tmp_path / "other", None, print, lambda: hits.append(1))
    with MG.child_running():
        watch.on_estop()
    wait_until(lambda: hits == [1])
    child.close()
    parent.close()


def test_robot_sends_no_motion_after_stop(tmp_path):
    guard, watch, _, _ = owner(tmp_path)
    sent = []
    bot = R.Robot(run=lambda args, timeout=None: (sent.append((args[1], timeout)), type("r", (), {"returncode": 0, "stdout": "", "stderr": ""})())[1])
    bot.grip(100)
    assert sent == [("move", None)]              # 일시정지를 견디도록 시간 제한 없음
    with MG.child_running():
        watch.on_estop()
    with pytest.raises(R.RobotStop):
        bot.grip(100)
    assert len(sent) == 1
    bot._tool("gripper_tool", "info")            # 읽기는 된다
    assert len(sent) == 2
    guard.close()


def fake_server(order):
    asked = []

    def post(path, body):
        asked.append((path, body))
        if path == "/orders/external":
            return {"id": "o-1"}
        if path.endswith("/next"):
            return {"fruit": order[body["taken"]]}
        return {}

    return post, asked


def test_fruit_order_follows_server_changes():
    order = ["strawberry", "lemon", "grape"]
    post, asked = fake_server(order)
    server = SO.ServerOrder.open(list(order), post)
    got = []
    for name in run.fruit_sequence(list(order), server):
        got.append(name)
        if len(got) == 1:
            order[1:] = ["grape", "lemon"]       # 첫 과일을 꽂는 동안 토톡이 바꿨다
    assert got == ["strawberry", "grape", "lemon"]
    assert [b["taken"] for p, b in asked if p.endswith("/next")] == [0, 1, 2]


def test_without_server_keeps_given_order():
    def down(path, body):
        raise OSError("refused")

    assert SO.ServerOrder.open(["lemon"], down) is None
    assert list(run.fruit_sequence(["lemon", "grape"])) == ["lemon", "grape"]


def test_lost_server_stops_instead_of_guessing():
    post, _ = fake_server(["lemon", "grape"])
    server = SO.ServerOrder.open(["lemon", "grape"], post)

    def down(path, body):
        raise OSError("timeout")

    server._post = down
    with pytest.raises(SO.OrderLost):
        server.next(sleep=lambda s: None)
