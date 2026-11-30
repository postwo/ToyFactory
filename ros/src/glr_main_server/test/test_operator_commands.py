"""작업자 명령 처리 시험 (ROS 없이, 가짜 스킬·가짜 LIMO)."""
from glr_main_server.operator_commands import handle
from glr_main_server.skills import MockSkillRunner, SkillResult, UnavailableSkillRunner
from glr_main_server.state_machine import CREATED, DONE, PAUSED, RUNNING

from test_state_events import arrive, codes, make, wait_for


def test_nothing_to_do_changes_nothing(tmp_path):
    manager, _, events = make(tmp_path)
    try:
        for command in ('START', 'PAUSE', 'RESUME', 'ACK_MATCH', 'ACK_PACK_CHECK', 'ACK_COLLECTED', 'JUMP', ''):
            handle(command, manager)

        assert events == [] and manager.list() == []
    finally:
        manager.shutdown()


def test_start_pause_resume(tmp_path):
    manager, store, events = make(tmp_path)
    try:
        order = manager.create(['kiwi'])
        handle(' START\n', manager)
        assert order.state == RUNNING

        handle('PAUSE', manager)
        assert order.state == PAUSED
        handle('RESUME', manager)
        arrive(store)

        assert wait_for(lambda: order.state == DONE)
        assert codes(events)[:2] == ['OPERATOR_PAUSE', 'OPERATOR_RESUME']
    finally:
        manager.shutdown()


def test_start_is_refused_without_a_real_runner(tmp_path):
    manager, _, _ = make(tmp_path, runner=UnavailableSkillRunner())
    try:
        order = manager.create(['kiwi'])

        assert handle('START', manager).startswith('거절')
        assert order.state == CREATED
    finally:
        manager.shutdown()


class ScanFailsOnce(MockSkillRunner):
    failed = False

    def run(self, skill, target, cancel, timeout_s):
        if skill == 'scan' and not self.failed:
            self.failed = True
            return SkillResult(False, reason='not found')
        return super().run(skill, target, cancel, timeout_s)


def test_ack_match_scans_again_and_reports_success(tmp_path):
    manager, store, events = make(tmp_path, runner=ScanFailsOnce(0.01, {}))
    try:
        order = manager.create(['kiwi'])
        handle('START', manager)
        arrive(store)
        assert wait_for(lambda: order.state == PAUSED)

        handle('ACK_MATCH', manager)

        assert wait_for(lambda: order.state == DONE)
        sequence = codes(events)
        assert sequence.index('MATCH_FAIL') < sequence.index('MATCH_OK') < sequence.index('SKEWERING')
    finally:
        manager.shutdown()


def test_ack_match_does_not_resume_a_user_pause(tmp_path):
    manager, _, _ = make(tmp_path)
    try:
        order = manager.create(['kiwi'])
        handle('START', manager)
        handle('PAUSE', manager)

        handle('ACK_MATCH', manager)

        assert order.state == PAUSED
    finally:
        manager.shutdown()
