import { describe, expect, it } from 'vitest';
import { RosbridgeClient } from '../../../shared/rosbridge';
import { FakeChannel, FakeTimers } from '../../../shared/rosbridge/testDoubles';
import { PackingReportMonitor } from './PackingReportMonitor';
import { ProcessStore } from './ProcessStore';

function setup() {
  const channel = new FakeChannel();
  const rosbridge = new RosbridgeClient(() => channel, 2000, new FakeTimers());
  rosbridge.start();
  channel.handlers.onOpen();
  const store = new ProcessStore(rosbridge, '/state_event');
  const monitor = new PackingReportMonitor(rosbridge, '/packing/report', store);
  store.start();
  monitor.start();
  const send = (body: object) => channel.publish('/packing/report', { data: JSON.stringify(body) });
  const codes = () => store.snapshot.getSnapshot().history.map((event) => event.code).reverse();
  return { channel, store, monitor, send, codes };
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

  it('멈춘 뒤에는 받지 않는다', () => {
    const { monitor, send, codes } = setup();
    monitor.stop();
    send(step);

    expect(codes()).toEqual([]);
  });
});
