"""LIMO 상태 추정 시험 (ROS 없이, 가짜 시계). LIMO 가 실제로 내보내는 토픽 순서를 그대로 흉내 낸다."""
import json

from glr_main_server.limo_state_estimator import DOCKED, DRIVING, IDLE, REVERSING, LimoStateEstimator


class Rig:
    def __init__(self, **kw):
        self.now = 100.0
        self.est = LimoStateEstimator(clock=lambda: self.now, **kw)

    def event(self, code):
        self.est.on_state_event(json.dumps({'code': code}))

    def run(self, seconds, linear=0.0, angular=0.0, hz=20):
        """속도 명령을 hz 로 내보내며 시간을 흘린다 (LIMO 는 서 있어도 0 을 계속 낸다)."""
        for _ in range(int(seconds * hz)):
            self.now += 1.0 / hz
            self.est.on_cmd_vel(linear, angular)
            self.est.update()


def test_starts_idle_and_alive_only_while_cmd_vel_arrives():
    r = Rig()
    assert r.est.state == IDLE and not r.est.alive()
    r.run(0.5)
    assert r.est.alive()
    r.now += 3.0
    assert not r.est.alive()                     # /cmd_vel 이 끊기면 서버가 offline 으로 본다


def test_full_cycle_depart_dock_return():
    r = Rig()
    r.run(1.0)
    r.event('DRIVING'); r.run(3.0, linear=0.2)
    assert r.est.update() == DRIVING
    r.event('ARRIVED'); r.run(5.0)
    assert r.est.update() == DOCKED               # 서 있어도 DOCKED 를 유지한다
    r.est.on_suction_done()
    assert r.est.state == REVERSING
    r.run(3.0, linear=-0.15)
    assert r.est.update() == REVERSING
    r.run(1.2)                                    # 후진이 멈추고 1초 지남
    assert r.est.update() == IDLE


def test_suction_done_only_counts_when_docked():
    r = Rig()
    r.run(0.5)
    r.est.on_suction_done()                       # LIMO 도 DOCKED 가 아니면 무시한다
    assert r.est.state == IDLE
    r.event('DRIVING'); r.run(1.0, linear=0.2)
    r.est.on_suction_done()
    assert r.est.state == DRIVING


def test_driving_stall_returns_to_idle():
    r = Rig(driving_stall_s=4.0)
    r.event('DRIVING'); r.run(2.0, linear=0.2)
    r.run(3.0)                                    # 3초 서 있음: 아직 DRIVING
    assert r.est.update() == DRIVING
    r.run(2.0)                                    # 라인을 잃고 멈춘 지 4초 넘음
    assert r.est.update() == IDLE


def test_reverse_that_never_moves_times_out_to_idle():
    r = Rig(reverse_start_timeout_s=5.0)
    r.event('DRIVING'); r.run(1.0, linear=0.2); r.event('ARRIVED'); r.run(1.0)
    r.est.on_suction_done()
    r.run(4.0)
    assert r.est.update() == REVERSING
    r.run(2.0)
    assert r.est.update() == IDLE                 # odom 이 없어 후진을 못 한 경우 등


def test_pause_freezes_the_clock():
    r = Rig(driving_stall_s=4.0)
    r.event('DRIVING'); r.run(2.0, linear=0.2)
    r.event('OPERATOR_PAUSE'); r.run(30.0)        # 정지 중 속도 0
    assert r.est.update() == DRIVING
    r.event('OPERATOR_RESUME'); r.run(2.0, linear=0.2)
    assert r.est.update() == DRIVING


def test_stop_signal_and_bad_input():
    r = Rig()
    r.event('DRIVING'); r.run(1.0, linear=0.2)
    r.est.on_stop_signal()
    assert r.est.state == IDLE
    r.est.on_state_event('not json')              # 깨진 입력은 무시
    r.est.on_state_event('[1, 2]')
    assert r.est.state == IDLE
