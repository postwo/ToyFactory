import { describe, expect, it } from 'vitest';
import type { ProcessConfig } from '../../../config/env';
import { RosbridgeClient } from '../../../shared/rosbridge';
import { FakeChannel, FakeTimers } from '../../../shared/rosbridge/testDoubles';
import { createProcessServices } from './createProcessServices';
import { DEMO_EVENT_GAP_MS } from './demo';

const CONFIG: ProcessConfig = {
  stateTopic: '/state_event', commandTopic: '/operator_command', odometryTopic: '/odom', jointStatesTopic: '/fr5/joint_states',
  cardTopic: '/card', twinTopic: '/twin/metrics', cameraFrameTopic: '/info', lineErrorTopic: '/line_error', cameraHealthTopic: '/health', packingReportTopic: '/packing/report', commandTimeoutMs: 5000, requestTimeoutMs: 1000, mainServerPath: '/main-server',
};

function setup(search: string) {
  const channel = new FakeChannel();
  const rosbridge = new RosbridgeClient(() => channel, 2000, new FakeTimers());
  rosbridge.start();
  channel.handlers.onOpen();
  const clock = { time: 10_000_000, now() { return this.time; } };
  const safe = async () => ({ estop: false });
  const services = createProcessServices({
    config: CONFIG, rosbridge, search, clock, timers: new FakeTimers(),
    server: { emergencyStop: safe, reset: safe, status: safe },
  });
  services.start();
  const states = () => {
    services.reception.refresh();
    return Object.fromEntries(services.reception.rows.getSnapshot().map((row) => [row.name, row.state]));
  };
  return { services, channel, clock, states };
}

describe('ReceptionMonitor', () => {
  it('받은 토픽만 정상이고 시간이 지나면 끊김', () => {
    const { channel, clock, states } = setup('');
    channel.publish('/line_error', {});

    expect(states()['/line_error']).toBe('ok');
    expect(states()['/station']).toBe('waiting');

    clock.time += 600;

    expect(states()['/line_error']).toBe('lost');
  });

  it('멈춘 뒤에는 받지 않는다', () => {
    const { services, channel, states } = setup('');
    services.dispose();
    channel.publish('/line_error', {});

    expect(states()['/line_error']).toBe('waiting');
  });

  it('데모의 끊김 상황은 FR5 만 끊고, 보내는 곳 없는 토픽은 대기', () => {
    const { states } = setup('?demo=normal&twin=cut');

    expect(states()).toMatchObject({
      '/odom': 'ok', '/fr5/joint_states': 'waiting', '/fr5/gripper_position': 'waiting', '/arm_status': 'waiting',
    });
  });
});

describe('TimelineRecorder', () => {
  it('데모의 지난 사건은 간격을 두고 쌓이고, 그 뒤 시계는 지금이다', () => {
    const { services, clock } = setup('?demo=normal');
    const record = services.timeline.record.getSnapshot()!;
    const [first] = record.segments;

    expect(first!.end! - first!.start).toBe(DEMO_EVENT_GAP_MS);
    expect(record.partial).toBe(false);
    expect(services.clock.now()).toBe(clock.time);
  });
});
