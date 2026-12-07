import { describe, expect, it } from 'vitest';
import { RosbridgeClient } from '../../../shared/rosbridge';
import { FakeChannel, FakeTimers } from '../../../shared/rosbridge/testDoubles';
import { latencyReading, lineReading, parseHealth, parseLineError } from '../domain/metrics';
import { MetricMonitor } from './MetricMonitor';

describe('라인 오차', () => {
  const found = { found: true, error: -0.25, failRatio: 0.1 };

  it('형식이 아니면 읽지 않는다', () => {
    expect(parseLineError({})).toBeNull();
    expect(parseLineError({ found: true, error: -0.25, fail_ratio: 0.1 })).toEqual(found);
  });

  it('받기 전, 정상, 끊김', () => {
    expect(lineReading(null, 0).state).toBe('waiting');
    expect(lineReading(found, 500)).toMatchObject({ state: 'ok', value: -0.25, hint: expect.stringContaining('10%') });
    expect(lineReading(found, 501)).toMatchObject({ state: 'stopped', value: null });
  });

  it('선을 못 찾으면 0 을 값으로 보여 주지 않는다', () => {
    expect(lineReading({ found: false, error: 0, failRatio: 1 }, 0)).toMatchObject({ state: 'warn', value: null });
  });
});

describe('YOLO 지연', () => {
  const sample = { rateHz: 10, latencyMs: 80, mock: false };

  it('상태 메시지를 읽는다', () => {
    expect(parseHealth({ rate_hz: 10, latency_ms: 80, mock: false })).toEqual(sample);
    expect(parseHealth({ rate_hz: 10 })).toBeNull();
  });

  it('기준을 넘으면 경고, 오래 안 오면 끊김', () => {
    expect(latencyReading(sample, 3000)).toMatchObject({ state: 'ok', value: 80 });
    expect(latencyReading({ ...sample, latencyMs: 1001 }, 0).state).toBe('warn');
    expect(latencyReading(sample, 3001)).toMatchObject({ state: 'stopped', value: null });
  });

  it('인식이 멈춘 0 ms 는 빠른 것으로 보지 않는다', () => {
    expect(latencyReading({ rateHz: 0, latencyMs: 0, mock: false }, 0)).toMatchObject({ state: 'warn', value: null });
  });

  it('가짜 데이터면 알려 준다', () => {
    expect(latencyReading({ ...sample, mock: true }, 0).hint).toContain('가짜 데이터');
  });
});

describe('MetricMonitor', () => {
  it('받은 값을 보관하고 시간이 지나면 끊김으로 바꾼다', () => {
    const channel = new FakeChannel();
    const rosbridge = new RosbridgeClient(() => channel, 2000, new FakeTimers());
    rosbridge.start();
    channel.handlers.onOpen();
    const clock = { time: 0, now() { return this.time; } };
    const monitor = new MetricMonitor(
      rosbridge, { topic: '/line', type: 'x', throttleMs: 100 }, { parse: parseLineError, read: lineReading },
      clock, new FakeTimers(),
    );
    monitor.start();
    channel.publish('/line', {});
    expect(monitor.snapshot.getSnapshot().state).toBe('waiting');

    channel.publish('/line', { found: true, error: 0.5 });
    expect(monitor.snapshot.getSnapshot()).toMatchObject({ state: 'ok', value: 0.5, trend: [{ time: 0, value: 0.5 }] });

    clock.time = 61_000;
    monitor.refresh();
    expect(monitor.snapshot.getSnapshot()).toMatchObject({ state: 'stopped', trend: [] });
  });
});
