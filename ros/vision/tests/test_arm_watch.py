"""arm_watch (라이브 화면이 실제 팔 위치를 읽어 칸 맞춤을 멈추고 다시 시작) 와 kitbox_view.reset_fit_cache. 로봇 없이 가짜 읽기로 본다."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "kitting"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import arm_watch as AW  # noqa: E402

KIT = ([486.6, -711.4, 431.5], [-152.5, 15.5, -174.2])     # scan_kitbox_r (live_workbox TCP2_DEFAULT)
SHOW = "관절 [deg]: 1 2 3 4 5 6\nTCP 위치 [mm]: x 486.650, y -711.456, z 431.461\nTCP 자세 [deg]: rx -152.503, ry 15.536, rz -174.222\n"


def watch(reads):
    it = iter(reads)
    w = AW.ArmWatch(reader=lambda: next(it))
    w.set_target(KIT)
    return w


def test_parse_show_reads_pose_tool_output():
    xyz, rpy = AW.parse_show(SHOW)
    assert xyz == [486.65, -711.456, 431.461] and rpy == [-152.503, 15.536, -174.222]
    assert AW.parse_show("로봇 연결 실패") is None


def test_at_pose_only_when_still_and_near():
    other = ([600.0, -300.0, 300.0], [-179.9, 0.0, -109.3])
    w = watch([KIT, KIT, "busy", other, other, KIT, KIT])
    assert [w.step() for _ in range(7)] == ["moving", "at", "moving", "moving", "away", "moving", "at"]
    assert w.changes == 3     # 처음 도착, 떠남, 돌아옴 → live_workbox 가 그때마다 처음부터 맞춘다


def test_angle_wraps_around_180():
    a = ([0, 0, 0], [179.6, 0, -179.9])
    b = ([0, 0, 0], [-179.9, 0, 179.8])
    assert AW.near(a, b)


def test_no_server_means_unknown_and_old_behaviour():
    w = watch(["off", "off"])
    assert w.step() == "off" and w.note("scan_kitbox_r") == ""     # 꺼져 있으면 칸 맞춤을 막지 않는다 (예전과 같음)


def test_read_never_starts_a_server(monkeypatch):
    monkeypatch.setattr(AW.fr5_client, "server_socket", lambda: None)
    monkeypatch.setattr(AW.fr5_client, "ensure_server", lambda *a, **k: (_ for _ in ()).throw(AssertionError("켜면 안 된다")))
    assert AW.read_tcp() == "off"


def test_read_asks_server_not_to_log(monkeypatch):
    sent = {}

    def send(sock, args, env, timeout):
        sent.update(args=args, env=env, timeout=timeout)
        return AW.fr5_client.Result(0, SHOW)
    monkeypatch.setattr(AW.fr5_client, "server_socket", lambda: "/tmp/x.sock")
    monkeypatch.setattr(AW.fr5_client, "_send", send)
    assert AW.read_tcp() == ([486.65, -711.456, 431.461], [-152.503, 15.536, -174.222])
    assert sent["args"] == ["pose_tool", "show"] and sent["env"] == {"GLR_NO_RUNLOG": "1"} and sent["timeout"] == AW.READ_TIMEOUT_S


def test_busy_server_is_moving(monkeypatch):
    import socket

    def send(*a):
        raise socket.timeout()
    monkeypatch.setattr(AW.fr5_client, "server_socket", lambda: "/tmp/x.sock")
    monkeypatch.setattr(AW.fr5_client, "_send", send)
    assert AW.read_tcp() == "busy"


def test_reset_fit_cache_drops_cached_fit_and_late_background_result():
    import kitbox_view as KV
    KV._CACHE.update(fit="엉뚱한 맞춤", key=("k",), found_t=1e12)
    KV._RIM[:] = [120.0]
    gen = KV._CACHE["gen"]
    KV.reset_fit_cache()
    assert KV._CACHE["fit"] is None and KV._CACHE["key"] is None and KV._RIM == [] and KV._CACHE["gen"] == gen + 1
