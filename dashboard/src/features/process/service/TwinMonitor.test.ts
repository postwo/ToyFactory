import { describe, expect, it } from 'vitest';
import { RosbridgeClient } from '../../../shared/rosbridge';
import { FakeChannel, FakeTimers } from '../../../shared/rosbridge/testDoubles';
import type { EventCode } from '../domain/events';
import { DEMO_TWINS, demoTwinName, type DemoTwinName } from './demo';
import { TWIN_LOG_REPEAT_MS, TwinMonitor } from './TwinMonitor';

function setup() {
  const channel = new FakeChannel();
  const rosbridge = new RosbridgeClient(() => channel, 2000, new FakeTimers());
  rosbridge.start();
  channel.handlers.onOpen();
  const clock = { time: 0, now() { return this.time; } };
  const logged: EventCode[] = [];
  const monitor = new TwinMonitor(rosbridge, '/twin/metrics', { record: (code) => logged.push(code) }, clock, new FakeTimers());
  monitor.start();
  const feed = (time: number, name: DemoTwinName) => {
    clock.time = time;
    channel.publish('/twin/metrics', { data: JSON.stringify(DEMO_TWINS[name]) });
  };
  const wait = (time: number) => {
    clock.time = time;
    monitor.refresh();
  };
  return { monitor, logged, feed, wait, snapshot: () => monitor.snapshot.getSnapshot() };
}

describe('TwinMonitor', () => {
  it('처음에는 대기이고 아무것도 기록하지 않는다', () => {
    const { wait, snapshot, logged } = setup();
    wait(10_000);

    expect(snapshot().verdict.state).toBe('waiting');
    expect(logged).toEqual([]);
  });

  it('늦음이 이어져도 바뀌는 순간에 한 번만 기록한다', () => {
    const { feed, logged } = setup();
    feed(0, 'ok');
    feed(500, 'warn');
    feed(1000, 'warn');

    expect(logged).toEqual(['TWIN_LAG']);
  });

  it('메시지가 끊기면 시간이 지나 멈춤으로 바뀌고 기록한다', () => {
    const { feed, wait, snapshot, logged } = setup();
    feed(0, 'ok');
    wait(2000);

    expect(snapshot().verdict.state).toBe('stale');
    expect(logged).toEqual(['TWIN_STALE']);
  });

  it('기준 근처에서 오르내리면 정한 간격 안에는 다시 기록하지 않는다', () => {
    const { feed, logged } = setup();
    feed(0, 'warn');
    feed(500, 'ok');
    feed(1000, 'warn');
    feed(1500, 'ok');
    feed(TWIN_LOG_REPEAT_MS, 'warn');

    expect(logged).toEqual(['TWIN_LAG', 'TWIN_LAG']);
  });

  it('추이는 최근 1분만 남긴다', () => {
    const { feed, snapshot } = setup();
    feed(0, 'ok');
    feed(30_000, 'warn');
    feed(61_000, 'ok');

    expect(snapshot().latency).toEqual([{ time: 30_000, value: 140 }, { time: 61_000, value: 60 }]);
  });

  it('멈춘 뒤에는 구독이 없다', () => {
    const { monitor, feed, snapshot } = setup();
    monitor.stop();
    feed(0, 'ok');

    expect(snapshot().sample).toBeNull();
  });
});

describe('demoTwinName', () => {
  it.each([['', 'ok'], ['?twin=warn', 'warn'], ['?demo=idle&twin=cut', 'cut'], ['?twin=toString', 'ok']])('%j → %s', (search, name) => {
    expect(demoTwinName(search)).toBe(name);
  });
});
