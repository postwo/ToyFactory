import { describe, expect, it } from 'vitest';
import { RosbridgeClient } from '../../../shared/rosbridge';
import { FakeChannel, FakeTimers } from '../../../shared/rosbridge/testDoubles';
import { PackingReportMonitor, REPLAY_WINDOW_MS } from './PackingReportMonitor';
import { ProcessStore } from './ProcessStore';

function setup({ settled = true } = {}) {
  let now = 0;
  const clock = { now: () => now };
  const channel = new FakeChannel();
  const rosbridge = new RosbridgeClient(() => channel, 2000, new FakeTimers());
  rosbridge.start();
  const store = new ProcessStore(rosbridge, '/state_event', clock);
  const monitor = new PackingReportMonitor(rosbridge, '/packing/report', store, clock);
  store.start();
  monitor.start();
  channel.handlers.onOpen();
  // 보통의 시험은 접속 직후의 지난 보고 구간이 지난 뒤의 보고입니다.
  if (settled) now = REPLAY_WINDOW_MS;
  const send = (body: object) => channel.publish('/packing/report', { data: JSON.stringify(body) });
  const codes = () => store.snapshot.getSnapshot().history.map((event) => event.code).reverse();
  return { channel, store, monitor, send, codes, advance: (ms: number) => { now += ms; } };
}

const step = { phase: 'DESCEND', state: 'DESCENT_STEP', stopped: false };

describe('PackingReportMonitor', () => {
  it('단계마다 오는 보고는 한 번만 남긴다', () => {
    const { send, codes, store } = setup();
    send(step);
    send(step);
    send({ phase: 'DESCEND', state: 'STOP_LID_SLIP', stopped: true });

    expect(codes()).toEqual(['PACKING', 'PACK_CHECK_FAIL']);
    expect(store.snapshot.getSnapshot().process.issue).toBe('PACK_RETRY');
  });

  it('/state_event 로 이미 받은 사건은 다시 남기지 않는다', () => {
    const { channel, send, codes } = setup();
    channel.publish('/state_event', { data: '{"code":"PACKING"}' });
    send(step);

    expect(codes()).toEqual(['PACKING']);
  });

  it('통과 판정은 틈과 기울기를 화면 상태에 넣는다', () => {
    const { send, store } = setup();
    send({ phase: 'CLOSURE', state: 'KIT_READY', gap_mm: 3.2, tilt_deg: 1.1 });

    const { packPassed, measurements } = store.snapshot.getSnapshot().process;
    expect(packPassed).toBe(true);
    expect(measurements).toMatchObject({ gapMm: 3.2, tiltDeg: 1.1 });
  });

  it('접속하자마자 한꺼번에 오는 지난 보고는 사건으로 남기지 않는다', () => {
    const { send, codes, advance } = setup({ settled: false });
    send(step);
    send({ phase: 'CLOSURE', state: 'KIT_READY' });
    send({ phase: 'CLOSURE', state: 'RETRY_CLOSURE' });
    send({ phase: 'CLOSURE', state: 'KIT_READY' });
    expect(codes()).toEqual([]);

    advance(REPLAY_WINDOW_MS);
    send({ phase: 'CLOSURE', state: 'RETRY_CLOSURE' });
    expect(codes()).toEqual(['PACK_RETRY']);
  });

  it('다시 접속하면 그때 오는 지난 보고도 버린다', () => {
    const { channel, send, codes, advance } = setup();
    channel.handlers.onClose();
    channel.handlers.onOpen();
    send({ phase: 'CLOSURE', state: 'RETRY_CLOSURE' });
    expect(codes()).toEqual([]);

    advance(REPLAY_WINDOW_MS);
    send({ phase: 'CLOSURE', state: 'RETRY_CLOSURE' });
    expect(codes()).toEqual(['PACK_RETRY']);
  });

  it('멈춘 뒤에는 받지 않는다', () => {
    const { monitor, send, codes } = setup();
    monitor.stop();
    send(step);

    expect(codes()).toEqual([]);
  });
});
