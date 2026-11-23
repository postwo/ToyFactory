"""두 도메인 동시 통신 확인용 자체 시험.

각 도메인에 테스트 토픽 /bridge_test 를 발행·구독해서
  1) 각 도메인에서 자기 메시지를 받는지
  2) 한 도메인의 메시지가 다른 도메인으로 새지 않는지
를 확인한다. 항상 mock 도메인(기본 10/11)만 쓴다.
사용: ros2 run glr_main_server bridge_selftest [--limo 10 --control 11]
"""
import argparse
import sys
import time

from std_msgs.msg import String

from glr_main_server.ros_bridge import RosBridge


def run(limo: int, control: int, wait_s: float = 3.0) -> bool:
    bridge = RosBridge(limo, control, node_name='bridge_selftest')
    got: dict[str, list[str]] = {'limo': [], 'control': []}
    for runner in (bridge.limo, bridge.control):
        runner.subscribe(String, '/bridge_test',
                         lambda m, r=runner: got[r.label].append(m.data))
    bridge.start()
    deadline = time.monotonic() + wait_s
    while time.monotonic() < deadline:   # discovery 시간을 주며 반복 발행
        for runner in (bridge.limo, bridge.control):
            runner.publish(String, '/bridge_test', String(data=f'from-{runner.label}'))
        time.sleep(0.2)
    bridge.shutdown()

    ok_own = ('from-limo' in got['limo']) and ('from-control' in got['control'])
    leaked = ('from-control' in got['limo']) or ('from-limo' in got['control'])
    print(f'domain {limo}(limo)    받은 메시지: {sorted(set(got["limo"]))}')
    print(f'domain {control}(control) 받은 메시지: {sorted(set(got["control"]))}')
    print(f'자기 도메인 수신: {"OK" if ok_own else "FAIL"}, 도메인 분리: {"FAIL(누수)" if leaked else "OK"}')
    return ok_own and not leaked


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument('--limo', type=int, default=10)
    p.add_argument('--control', type=int, default=11)
    a = p.parse_args()
    sys.exit(0 if run(a.limo, a.control) else 1)


if __name__ == '__main__':
    main()
