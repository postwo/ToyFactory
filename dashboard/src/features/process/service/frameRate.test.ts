import { describe, expect, it } from 'vitest';
import { RosbridgeClient } from '../../../shared/rosbridge';
import { FakeChannel, FakeTimers } from '../../../shared/rosbridge/testDoubles';
import { frameRate } from '../domain/frameRate';
import { FrameRateMonitor } from './FrameRateMonitor';

/** 0 부터 step 간격으로 count 개 */
const every = (step: number, count: number) => Array.from({ length: count }, (_, i) => i * step);

describe('frameRate', () => {
  it('받은 적이 없으면 대기, 하나뿐이면 재는 중', () => {
    expect(frameRate([], 0)).toEqual({ state: 'waiting', fps: null });
    expect(frameRate([0], 100)).toEqual({ state: 'measuring', fps: null });
  });

  it('간격으로 초당 장수를 센다', () => {
    const rate = frameRate(every(40, 51), 2000);

    expect(rate.state).toBe('ok');
    expect(rate.fps).toBeCloseTo(25);
  });

  it('설정 10fps 근처(9.x)는 정상, 8 미만이면 경고', () => {
    // 10fps 로 보내는 영상이 조금 늦게 온 경우: 2초에 19장(약 9.5fps)
    expect(frameRate(every(105, 19), 2000)).toMatchObject({ state: 'ok' });
    expect(frameRate(every(200, 11), 2000)).toMatchObject({ state: 'low', fps: 5 });
  });

  it('오래 안 오면 0 이고 끊김', () => {
    expect(frameRate(every(40, 10), 3000)).toEqual({ state: 'stopped', fps: 0 });
  });
});

describe('FrameRateMonitor', () => {
  it('간격 제한 없이 구독하고, 받은 속도를 보여 준다', () => {
    const channel = new FakeChannel();
    const rosbridge = new RosbridgeClient(() => channel, 2000, new FakeTimers());
    rosbridge.start();
    channel.handlers.onOpen();
    const clock = { time: 0, now() { return this.time; } };
    const monitor = new FrameRateMonitor(rosbridge, '/info', clock, new FakeTimers());
    monitor.start();
    for (let i = 0; i <= 200; i += 1) {
      clock.time = i * 50;
      channel.publish('/info', {});
    }
    monitor.refresh();

    expect(channel.sent.find((packet) => packet.topic === '/info')).not.toHaveProperty('throttle_rate');
    expect(monitor.snapshot.getSnapshot().fps).toBeCloseTo(20);

    clock.time += 2000;
    monitor.refresh();

    expect(monitor.snapshot.getSnapshot().state).toBe('stopped');
  });
});
