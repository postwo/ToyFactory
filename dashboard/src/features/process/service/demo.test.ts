import { describe, expect, it } from 'vitest';
import type { ProcessConfig } from '../../../config/env';
import { RosbridgeClient } from '../../../shared/rosbridge';
import { FakeChannel, FakeTimers } from '../../../shared/rosbridge/testDoubles';
import { describeProcess } from '../domain/viewModel';
import { createProcessServices } from './createProcessServices';
import { DEMO_SCENARIOS, demoName, type DemoName } from './demo';
import type { SafetyServer } from './MainServerClient';

const CONFIG: ProcessConfig = {
  stateTopic: '/state_event', commandTopic: '/operator_command', odometryTopic: '/odom', jointStatesTopic: '/joints',
  twinTopic: '/twin/metrics', cameraFrameTopic: '/info', lineErrorTopic: '/line_error', cameraHealthTopic: '/health', packingReportTopic: '/packing/report',
  cardTopic: '/card', commandTimeoutMs: 5000, requestTimeoutMs: 1000, mainServerPath: '/main-server',
};

function setup(search: string) {
  const channel = new FakeChannel();
  const rosbridge = new RosbridgeClient(() => channel, 2000, new FakeTimers());
  rosbridge.start();
  channel.handlers.onOpen();
  const calls: string[] = [];
  const answer = (name: string, estop: boolean) => async () => {
    calls.push(name);
    return { estop };
  };
  const server: SafetyServer = { emergencyStop: answer('stop', true), reset: answer('reset', false), status: answer('status', false) };
  const timers = new FakeTimers();
  const services = createProcessServices({ config: CONFIG, rosbridge, search, server, timers });
  services.start();
  const state = () => services.store.snapshot.getSnapshot().process;
  const published = () => channel.sent.filter((packet) => packet.op === 'publish');
  return { services, timers, calls, state, published };
}

describe('demoName', () => {
  it.each([
    ['', null],
    ['?tab=1', null],
    ['?demo=packFail', 'packFail'],
    ['?demo=typo', 'idle'],
    ['?demo=', 'idle'],
    ['?demo=toString', 'idle'],
  ])('%j → %s', (search, expected) => {
    expect(demoName(search)).toBe(expected);
  });
});

describe('데모 상황', () => {
  const EXPECTED: Readonly<Record<DemoName, readonly [string, number | null]>> = {
    idle: ['idle', null], normal: ['running', 5], packRetry: ['warn', 5], packFail: ['fail', 5], person: ['person', 6],
    match: ['fail', 9], skewer: ['running', 10], paused: ['warn', 5], estop: ['estop', 5], done: ['done', 12],
  };

  it.each(Object.keys(DEMO_SCENARIOS) as DemoName[])('%s', (name) => {
    const { state } = setup(`?demo=${name}`);

    expect([describeProcess(state()).banner.kind, state().step]).toEqual(EXPECTED[name]);
  });
});

describe('데모의 주문 카드', () => {
  const card = (search: string) => setup(search);

  it('대기 데모에는 카드가 없다', () => {
    expect(card('?demo=idle').services.card.cardId.getSnapshot()).toBeNull();
  });

  it('진행 데모에는 카드가 온다', () => {
    expect(card('?demo=packFail').services.card.cardId.getSnapshot()).toBe('card_17_b');
  });

  it('리셋하면 카드를 지우고, 다시 시작하면 새로 받는다', async () => {
    const { services, timers } = card('?demo=estop');

    await services.safety.reset();
    expect(services.card.cardId.getSnapshot()).toBeNull();

    services.commander.send('START');
    timers.pending.forEach(({ task, ms }) => ms === 500 && task());
    expect(services.card.cardId.getSnapshot()).toBe('card_17_b');
  });
});

describe('createProcessServices', () => {
  it('데모의 명령은 실제 로봇으로 보내지 않고 가짜 로봇이 답한다', () => {
    const { services, timers, state, published } = setup('?demo=normal');

    services.commander.send('PAUSE');
    timers.pending.forEach(({ task, ms }) => ms === 500 && task());

    expect(published()).toEqual([]);
    expect(state().mode).toBe('PAUSED');
  });

  it('데모에서도 비상 정지는 실제 서버로 보낸다', async () => {
    const { services, calls, state } = setup('?demo=normal');

    await services.safety.stop();

    expect(calls).toEqual(['stop']);
    expect(state().mode).toBe('ESTOP');
  });

  it('데모의 리셋은 실제 서버를 풀지 않는다', async () => {
    const { services, calls, state } = setup('?demo=estop');

    await services.safety.reset();

    expect(calls).toEqual([]);
    expect(state().mode).toBe('IDLE');
  });

  it('데모가 아니면 명령을 rosbridge 로 보내고 서버 상태를 먼저 확인한다', () => {
    const { services, calls, published } = setup('');

    services.commander.send('START');

    expect(services.demo).toBeNull();
    expect(calls).toEqual(['status']);
    expect(published()).toHaveLength(1);
  });
});
