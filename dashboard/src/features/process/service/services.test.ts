import { describe, expect, it } from 'vitest';
import { RosbridgeClient } from '../../../shared/rosbridge';
import { FakeChannel, FakeTimers } from '../../../shared/rosbridge/testDoubles';
import { CardStore } from './CardStore';
import { MainServerClient, type EstopResult, type SafetyServer } from './MainServerClient';
import { MotionMonitor } from './MotionMonitor';
import { OperatorCommander } from './OperatorCommander';
import { ProcessStore } from './ProcessStore';
import { SafetyController } from './SafetyController';

function bridge(connected = true) {
  const channel = new FakeChannel();
  const client = new RosbridgeClient(() => channel, 2000, new FakeTimers());
  client.start();
  if (connected) channel.handlers.onOpen();
  const published = () => channel.sent.filter((packet) => packet.op === 'publish');
  const event = (code: string) => channel.publish('/state_event', { data: JSON.stringify({ code }) });
  return { channel, client, published, event };
}

function setup(connected = true) {
  const ros = bridge(connected);
  const timers = new FakeTimers();
  const clock = { time: 1000, now() { return this.time; } };
  const store = new ProcessStore(ros.client, '/state_event', clock);
  store.start();
  const commander = new OperatorCommander(ros.client, '/operator_command', store, 5000, timers);
  const state = () => store.snapshot.getSnapshot().process;
  return { ...ros, timers, clock, store, commander, state };
}

describe('ProcessStore', () => {
  it('/state_event 를 받아 상태와 기록을 바꾼다', () => {
    const { event, state, store } = setup();

    event('OPERATOR_START');
    event('DRIVING');

    expect(state()).toMatchObject({ mode: 'RUNNING', step: 6, startedAt: 1000 });
    expect(store.snapshot.getSnapshot().history.map((e) => e.code)).toEqual(['DRIVING', 'OPERATOR_START']);
  });

  it('읽을 수 없는 메시지는 무시한다', () => {
    const { channel, store } = setup();

    channel.publish('/state_event', { data: 'broken' });

    expect(store.snapshot.getSnapshot().history).toEqual([]);
  });

  it('멈추면 구독을 취소한다', () => {
    const { channel, store } = setup();
    store.stop();

    expect(channel.sent).toContainEqual({ op: 'unsubscribe', topic: '/state_event' });
  });
});

describe('CardStore', () => {
  function watch() {
    const base = setup();
    const cards = new CardStore(base.client, '/card', base.store);
    cards.start();
    const show = (id: string) => base.channel.publish('/card', { card_id: id });
    return { ...base, cards, show, id: () => cards.cardId.getSnapshot() };
  }

  it('카드 이름을 받아 보관하고 메시지 형식을 알려 구독한다', () => {
    const { channel, show, id } = watch();

    show('card_16_a');

    expect(id()).toBe('card_16_a');
    expect(channel.sent).toContainEqual({ op: 'subscribe', topic: '/card', type: 'glr_interfaces/CardOrder' });
  });

  it('카드 토픽이 없어도 /state_event 의 CARD_PARSED 에 실린 카드 이름을 쓴다', () => {
    const { channel, event, id } = watch();
    event('OPERATOR_START');
    channel.publish('/state_event', { data: JSON.stringify({ code: 'CARD_PARSED', round: 1, card_id: 'card_17_b' }) });

    expect(id()).toBe('card_17_b');
  });

  it('카드 이름이 없는 CARD_PARSED 는 보관한 카드를 지우지 않는다', () => {
    const { show, event, id } = watch();
    event('OPERATOR_START');
    show('card_16_a');
    event('CARD_PARSED');

    expect(id()).toBe('card_16_a');
  });

  it('첫 시작 전에 받은 카드는 시작해도 남는다', () => {
    const { show, event, id } = watch();
    show('card_16_a');

    event('OPERATOR_START');

    expect(id()).toBe('card_16_a');
  });

  it('다음 주문이 시작되면 지난 카드를 지운다', () => {
    const { show, event, clock, id } = watch();
    event('OPERATOR_START');
    show('card_16_a');
    event('DONE');
    expect(id()).toBe('card_16_a');

    clock.time = 9000;
    event('OPERATOR_START');

    expect(id()).toBeNull();
  });

  it('대기로 돌아가면 지운다', () => {
    const { show, event, store, id } = watch();
    event('OPERATOR_START');
    show('card_16_a');
    event('DONE');

    store.collected();

    expect(id()).toBeNull();
  });
});

describe('OperatorCommander', () => {
  it('명령을 보내고 확인 사건이 올 때까지 상태를 바꾸지 않는다', () => {
    const { commander, published, event, state } = setup();

    commander.send('START');

    expect(published()).toEqual([{ op: 'publish', topic: '/operator_command', msg: { data: 'START' } }]);
    expect(commander.status.getSnapshot()).toEqual({ kind: 'waiting', command: 'START' });
    expect(state().mode).toBe('IDLE');

    event('OPERATOR_START');
    expect(commander.status.getSnapshot()).toEqual({ kind: 'idle' });
    expect(state().mode).toBe('RUNNING');
  });

  it('상관없는 사건은 확인으로 보지 않는다', () => {
    const { commander, event } = setup();
    commander.send('PAUSE');

    event('DRIVING');

    expect(commander.status.getSnapshot().kind).toBe('waiting');
  });

  it('기다리는 동안 같은 명령은 다시 보내지 않는다', () => {
    const { commander, published } = setup();

    commander.send('PAUSE');
    commander.send('PAUSE');

    expect(published()).toHaveLength(1);
  });

  it('응답이 없으면 timeout 이고, 다시 보낼 수 있으며, 늦은 확인도 받는다', () => {
    const { commander, published, timers, event } = setup();
    commander.send('PAUSE');

    timers.pending[0]!.task();
    expect(commander.status.getSnapshot()).toEqual({ kind: 'timeout', command: 'PAUSE' });
    commander.send('PAUSE');
    expect(published()).toHaveLength(2);

    event('OPERATOR_PAUSE');
    expect(commander.status.getSnapshot()).toEqual({ kind: 'idle' });
    expect(timers.pending).toHaveLength(0);
  });

  it('연결이 없으면 unsent 이고 아무것도 보내지 않는다', () => {
    const { commander, published } = setup(false);

    commander.send('START');

    expect(commander.status.getSnapshot()).toEqual({ kind: 'unsent', command: 'START' });
    expect(published()).toEqual([]);
  });

  it('회수 확인은 보낸 뒤 바로 대기로 돌린다', () => {
    const { commander, event, state } = setup();
    event('OPERATOR_START');
    event('DONE');

    commander.send('ACK_COLLECTED');

    expect(state().mode).toBe('IDLE');
  });

  it('회수 확인을 못 보내면 완료 화면에 남는다', () => {
    const { commander, store, state } = setup(false);
    store.record('OPERATOR_START');
    store.record('DONE');

    commander.send('ACK_COLLECTED');

    expect(state().mode).toBe('DONE');
  });

  it('비상 정지는 기다리던 요청을 지운다', () => {
    const { commander, event } = setup();
    commander.send('RESUME');

    event('ESTOP_BUTTON');

    expect(commander.status.getSnapshot()).toEqual({ kind: 'idle' });
  });
});

/** 응답 시점을 직접 정하는 가짜 메인 서버 */
class FakeServer implements SafetyServer {
  readonly calls: string[] = [];
  private readonly waiting: Array<{ resolve: (result: EstopResult) => void; reject: (error: Error) => void }> = [];

  emergencyStop = () => this.call('stop');
  reset = () => this.call('reset');
  status = () => this.call('status');

  answer(index: number, estop: boolean): void {
    this.waiting[index]!.resolve({ estop });
  }
  fail(index: number): void {
    this.waiting[index]!.reject(new Error('down'));
  }

  private call(name: string): Promise<EstopResult> {
    this.calls.push(name);
    return new Promise((resolve, reject) => this.waiting.push({ resolve, reject }));
  }
}

function safetySetup() {
  const base = setup();
  const server = new FakeServer();
  const safety = new SafetyController(server, base.store);
  return { ...base, server, safety };
}

describe('SafetyController', () => {
  it('서버가 확인한 뒤에 비상 정지 상태가 된다', async () => {
    const { safety, server, state } = safetySetup();

    const done = safety.stop();
    expect(safety.status.getSnapshot().kind).toBe('stopping');
    expect(state().mode).toBe('IDLE');
    server.answer(0, true);
    await done;

    expect(state().mode).toBe('ESTOP');
    expect(safety.status.getSnapshot().kind).toBe('idle');
  });

  it('전송에 실패하면 멈췄다고 보여 주지 않는다', async () => {
    const { safety, server, state } = safetySetup();

    const done = safety.stop();
    server.fail(0);
    await done;

    expect(safety.status.getSnapshot().kind).toBe('stopFailed');
    expect(state().mode).toBe('IDLE');
  });

  it('앞 요청이 끝나지 않아도 정지를 다시 보낸다', () => {
    const { safety, server } = safetySetup();

    void safety.stop();
    void safety.stop();

    expect(server.calls).toEqual(['stop', 'stop']);
  });

  it('리셋이 확인되면 처음 상태가 된다', async () => {
    const { safety, server, store, state } = safetySetup();
    store.record('ESTOP_BUTTON');

    const done = safety.reset();
    expect(state().mode).toBe('ESTOP');
    server.answer(0, false);
    await done;

    expect(state().mode).toBe('IDLE');
  });

  it.each([
    ['서버가 풀지 않음', (server: FakeServer) => server.answer(0, true)],
    ['전송 실패', (server: FakeServer) => server.fail(0)],
  ])('리셋이 안 되면 비상 정지에 남는다: %s', async (_name, respond) => {
    const { safety, server, store, state } = safetySetup();
    store.record('ESTOP_BUTTON');

    const done = safety.reset();
    respond(server);
    await done;

    expect(state().mode).toBe('ESTOP');
    expect(safety.status.getSnapshot().kind).toBe('resetFailed');
  });

  it('리셋을 기다리는 중에 다시 정지하면 늦은 리셋 응답이 화면을 풀지 않는다', async () => {
    const { safety, server, store, state } = safetySetup();
    store.record('ESTOP_BUTTON');

    const reset = safety.reset();
    const stop = safety.stop();
    server.answer(1, true);
    await stop;
    server.answer(0, false);
    await reset;

    expect(state().mode).toBe('ESTOP');
  });

  it('열었을 때 서버가 비상 정지 중이면 그대로 보여 준다', async () => {
    const { safety, server, state } = safetySetup();

    const done = safety.sync();
    server.answer(0, true);
    await done;

    expect(state().mode).toBe('ESTOP');
  });

  it('열었을 때 서버에 못 붙으면 알린다', async () => {
    const { safety, server } = safetySetup();

    const done = safety.sync();
    server.fail(0);
    await done;

    expect(safety.status.getSnapshot().kind).toBe('unreachable');
  });
});

describe('MainServerClient', () => {
  const respond = async (body: string, status = 200) => {
    const original = globalThis.fetch;
    const calls: Array<[string, string]> = [];
    globalThis.fetch = async (url, init) => {
      calls.push([String(url), init?.method ?? 'GET']);
      return new Response(body, { status });
    };
    const client = new MainServerClient('/main-server', 1000);
    try {
      return { result: await client.emergencyStop(), calls };
    } finally {
      globalThis.fetch = original;
    }
  };

  it('프록시 경로로 POST 한다', async () => {
    const { result, calls } = await respond('{"estop": true}');

    expect(result).toEqual({ estop: true });
    expect(calls).toEqual([['/main-server/emergency_stop', 'POST']]);
  });

  it.each([
    ['HTML 응답', '<html></html>', 200],
    ['estop 없음', '{}', 200],
    ['서버 오류', '{"estop": true}', 500],
  ])('성공으로 보지 않는다: %s', async (_name, body, status) => {
    await expect(respond(body, status)).rejects.toThrow();
  });
});

describe('MotionMonitor', () => {
  function watch() {
    const ros = bridge();
    const clock = { time: 0, now() { return this.time; } };
    const monitor = new MotionMonitor(ros.client, { odometry: '/odom', joints: '/joints' }, clock, new FakeTimers());
    monitor.start();
    const feed = (time: number, linear: number, joint: number) => {
      clock.time = time;
      ros.channel.publish('/odom', { twist: { twist: { linear: { x: linear }, angular: { z: 0 } } } });
      ros.channel.publish('/joints', { position: [joint, 0, 0, 0, 0, 0] });
    };
    return { monitor, clock, feed, motion: () => monitor.motion.getSnapshot() };
  }

  const series = (feed: (t: number, v: number, q: number) => void, value: (i: number) => [number, number]) => {
    for (let i = 0; i <= 12; i += 1) feed(i * 100, ...value(i));
  };

  it('값이 없으면 알 수 없음', () => {
    expect(watch().motion()).toEqual({ limo: 'unknown', fr5: 'unknown' });
  });

  it('한 구간 동안 변화가 없으면 멈춤', () => {
    const { feed, motion } = watch();
    series(feed, () => [0.001, 1]);

    expect(motion()).toEqual({ limo: 'still', fr5: 'still' });
  });

  it('속도가 있거나 관절이 변하면 움직임', () => {
    const { feed, motion } = watch();
    series(feed, (i) => [0.2, i * 0.01]);

    expect(motion()).toEqual({ limo: 'moving', fr5: 'moving' });
  });

  it('지켜본 시간이 짧으면 멈췄다고 하지 않는다', () => {
    const { feed, motion } = watch();
    feed(0, 0, 0);
    feed(100, 0, 0);

    expect(motion()).toEqual({ limo: 'unknown', fr5: 'unknown' });
  });

  it('값이 끊기면 멈춤이 아니라 알 수 없음', () => {
    const { monitor, clock, feed, motion } = watch();
    series(feed, () => [0, 0]);

    clock.time = 5000;
    monitor.refresh();

    expect(motion()).toEqual({ limo: 'unknown', fr5: 'unknown' });
  });
});
