import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { createReplayServices } from '../../app/replayServices';
import type { AppConfig } from '../../config/env';
import { RosbridgeClient } from '../../shared/rosbridge';
import { FakeChannel, FakeTimers } from '../../shared/rosbridge/testDoubles';
import { createProcessServices } from '../process';
import { ReplayBarView } from './components/ReplayBar';
import { RunListView } from './components/RunList';
import { openingPosition, type RunMeta } from './domain/recording';
import { Recorder } from './service/Recorder';
import { ReplayController } from './service/ReplayController';
import { ReplayPublisher, ReplaySource, ReplayTimers } from './service/replayPorts';
import { MemoryRunStore } from './service/RunStore';

const PROCESS = {
  stateTopic: '/state_event', commandTopic: '/operator_command', odometryTopic: '/odom', jointStatesTopic: '/fr5/joint_states',
  cardTopic: '/card', twinTopic: '/twin/metrics', cameraFrameTopic: '/info', lineErrorTopic: '/line_error', cameraHealthTopic: '/health', packingReportTopic: '/packing/report', commandTimeoutMs: 5000, requestTimeoutMs: 1000, mainServerPath: '/main-server',
};

const camera = (topic: string) => ({
  enabled: true, topic, type: 'sensor_msgs/CompressedImage', throttleMs: 0, staleMs: 2000,
});

const CONFIG = { process: PROCESS, limoCamera: camera('/limo/cam'), fr5Camera: camera('/fr5/cam') } as unknown as AppConfig;

const START = 1_000_000;

function setup() {
  const channel = new FakeChannel();
  const rosbridge = new RosbridgeClient(() => channel, 2000, new FakeTimers());
  rosbridge.start();
  channel.handlers.onOpen();
  const clock = { time: START, now() { return this.time; } };
  const calls: string[] = [];
  const answer = (name: string, estop: boolean) => async () => {
    calls.push(name);
    return { estop };
  };
  const live = createProcessServices({
    config: PROCESS, rosbridge, search: '', clock, timers: new FakeTimers(),
    server: { emergencyStop: answer('stop', true), reset: answer('reset', false), status: answer('status', false) },
  });
  const store = new MemoryRunStore();
  const recorder = new Recorder({
    source: live.transport, process: live.store, store, clock, timers: new FakeTimers(),
    stateTopic: PROCESS.stateTopic, cardTopic: PROCESS.cardTopic,
    topics: [
      { topic: '/card', type: 'x', minIntervalMs: 0 },
      { topic: '/fr5/joint_states', type: 'x', minIntervalMs: 100 },
      { topic: '/limo/cam', type: 'x', minIntervalMs: 1000 },
    ],
  });
  recorder.start();
  live.start();
  const at = (seconds: number) => {
    clock.time = START + seconds * 1000;
  };
  const event = (seconds: number, code: string) => {
    at(seconds);
    channel.publish('/state_event', { data: JSON.stringify({ code }) });
  };
  const send = (seconds: number, topic: string, message: unknown) => {
    at(seconds);
    channel.publish(topic, message);
  };
  return { channel, rosbridge, clock, live, store, recorder, calls, at, event, send };
}

/** 카드 인식 → 키팅 → 20초에 작업자 정지 → 40초에 완료 */
async function recordRun() {
  const world = setup();
  const { send, event, recorder, store } = world;
  event(0, 'OPERATOR_START');
  send(1, '/card', { card_id: 'card_17_b' });
  event(2, 'CARD_PARSED');
  send(3, '/fr5/joint_states', { position: [1] });
  event(10, 'KITTING_DONE');
  event(20, 'OPERATOR_PAUSE');
  send(30, '/fr5/joint_states', { position: [2] });
  event(40, 'DONE');
  await recorder.flush();
  const [run] = await store.listRuns();
  return { ...world, run: run! };
}

function controllerFor(world: Awaited<ReturnType<typeof recordRun>>) {
  const sink = new RecordingSink();
  const timers = new ReplayTimers();
  const { controller: wired } = createReplayServices(CONFIG, world.live, sink);
  // 화면 한 벌을 만드는 방법은 앱의 것을 그대로 쓰고, 보관소와 시계만 시험용으로 바꿉니다.
  const createSession = (wired as unknown as { deps: { createSession: never } }).deps.createSession;
  const controller = new ReplayController<{ process: ReturnType<typeof createProcessServices> }>({
    store: world.store, recorder: world.recorder, createSession, clock: world.clock, timers,
    publisher: new ReplayPublisher(sink, [
      { from: '/fr5/joint_states', to: '/replay/fr5/joint_states', type: 'sensor_msgs/JointState' },
    ]),
  });
  const view = () => controller.state.getSnapshot().view!.process;
  const process = () => view().store.snapshot.getSnapshot().process;
  return { controller, sink, timers, view, process };
}

class RecordingSink {
  readonly sent: Array<[string, unknown]> = [];
  advertise(): void {}
  publish(topic: string, message: unknown): boolean {
    this.sent.push([topic, message]);
    return true;
  }
}

describe('Recorder', () => {
  it('시작부터 완료까지를 한 실행으로 남긴다', async () => {
    const { run, store, recorder } = await recordRun();

    expect(run).toMatchObject({ result: 'done', cardId: 'card_17_b', startedAt: START, endedAt: START + 40_000, gaps: false });
    expect(run.events).toEqual([{ t: START + 20_000, label: '작업자 정지' }]);
    expect(recorder.status.getSnapshot().recording).toBe(false);
    expect((await store.loadMessages(run.id)).map((message) => message.topic)).toEqual([
      '/state_event', '/card', '/state_event', '/fr5/joint_states', '/state_event', '/state_event',
      '/fr5/joint_states', '/state_event',
    ]);
  });

  it('시작 전의 값은 남기지 않고, 정한 간격보다 잦은 값은 버린다', async () => {
    const { send, event, recorder, store } = setup();
    send(0, '/fr5/joint_states', {});
    event(1, 'OPERATOR_START');
    [2, 2.5, 3.5].forEach((seconds) => send(seconds, '/limo/cam', {}));
    await recorder.flush();
    const [run] = await store.listRuns();

    expect((await store.loadMessages(run!.id)).map((message) => message.topic))
      .toEqual(['/state_event', '/limo/cam', '/limo/cam']);
  });

  it('비상 정지로 끝난 실행을 구분한다', async () => {
    const { event, recorder, store } = setup();
    event(0, 'OPERATOR_START');
    event(5, 'ESTOP_BUTTON');
    await recorder.flush();

    expect((await store.listRuns())[0]!.result).toBe('estop');
  });

  it('멈춘 동안에는 남기지 않고 빠진 구간이 있다고 표시한다', async () => {
    const { send, event, recorder, store } = setup();
    event(0, 'OPERATOR_START');
    recorder.setPaused(true);
    send(1, '/fr5/joint_states', {});
    event(2, 'DONE');
    await recorder.flush();
    const [run] = await store.listRuns();

    expect(run).toMatchObject({ result: 'done', gaps: true });
    expect(await store.loadMessages(run!.id)).toHaveLength(1);
  });

  it('저장에 실패하면 이유를 알린다', async () => {
    const { event, recorder, store } = setup();
    store.saveRun = async () => {
      throw new Error('용량 부족');
    };
    event(0, 'OPERATOR_START');
    await recorder.flush();

    expect(recorder.status.getSnapshot().error).toBe('용량 부족');
  });
});

describe('ReplayController', () => {
  it('실행을 열면 첫 사건 5초 전의 상태가 된다', async () => {
    const world = await recordRun();
    const { controller, process, view } = controllerFor(world);
    await controller.enter();
    await controller.open(world.run);

    expect(openingPosition(world.run)).toBe(15_000);
    expect(process()).toMatchObject({ mode: 'RUNNING', step: 5 });
    expect(view().card.cardId.getSnapshot()).toBe('card_17_b');
    expect(view().clock.now()).toBe(START + 15_000);
  });

  it('앞뒤로 옮기면 그 시점의 상태가 된다', async () => {
    const world = await recordRun();
    const { controller, process } = controllerFor(world);
    await controller.enter();
    await controller.open(world.run);
    controller.seek(25_000);
    expect(process().mode).toBe('PAUSED');

    controller.seek(5000);
    expect(process()).toMatchObject({ mode: 'RUNNING', step: 3 });

    controller.seek(999_999);
    expect(process().mode).toBe('DONE');
  });

  it('재생하면 시간이 흐르고 끝에서 멈춘다', async () => {
    const world = await recordRun();
    const { controller, timers, process } = controllerFor(world);
    await controller.enter();
    await controller.open(world.run);
    controller.play();
    world.clock.time += 6000;
    timers.tick();
    expect(controller.state.getSnapshot().position).toBe(21_000);
    expect(process().mode).toBe('PAUSED');

    world.clock.time += 60_000;
    timers.tick();
    expect(controller.state.getSnapshot()).toMatchObject({ position: 40_000, playing: false });
  });

  it('일시정지 중에도 재현 중임을 계속 알리고, 끝내면 멈춘다', async () => {
    const world = await recordRun();
    const { controller, sink, timers } = controllerFor(world);
    await controller.enter();
    await controller.open(world.run);
    sink.sent.length = 0;
    timers.tick();

    expect(sink.sent.map(([topic]) => topic)).toEqual(['/replay/control', '/replay/fr5/joint_states']);

    controller.exit();
    sink.sent.length = 0;
    timers.tick();

    expect(sink.sent).toEqual([]);
  });

  it('/replay/ 이름으로만 발행하고, 옮길 때는 마지막 값만 보낸다', async () => {
    const world = await recordRun();
    const { controller, sink } = controllerFor(world);
    await controller.enter();
    await controller.open(world.run);
    sink.sent.length = 0;
    controller.seek(35_000);

    expect(sink.sent.map(([topic]) => topic)).toEqual(['/replay/control', '/replay/fr5/joint_states']);
    expect(sink.sent[1]![1]).toEqual({ position: [2] });
    expect(JSON.parse((sink.sent[0]![1] as { data: string }).data))
      .toEqual({ run_id: world.run.id, t: 35, playing: false, seeking: true });
  });

  it('재현 화면의 명령은 로봇에 가지 않지만 비상 정지는 실시간에 간다', async () => {
    const world = await recordRun();
    const { controller, view } = controllerFor(world);
    await controller.enter();
    await controller.open(world.run);
    const before = world.channel.sent.length;
    view().commander.send('RESUME');
    expect(world.channel.sent).toHaveLength(before);

    await view().safety.stop();
    expect(world.calls).toContain('stop');
    expect(world.live.store.snapshot.getSnapshot().process.mode).toBe('ESTOP');
  });

  it('실시간으로 돌아오면 화면을 버리고 녹화를 다시 켠다', async () => {
    const world = await recordRun();
    const { controller, sink } = controllerFor(world);
    await controller.enter();
    expect(world.recorder.status.getSnapshot().paused).toBe(true);
    controller.exit();

    expect(controller.state.getSnapshot().view).toBeNull();
    expect(world.recorder.status.getSnapshot().paused).toBe(false);
    expect(sink.sent.at(-1)![0]).toBe('/replay/control');
  });
});

describe('ReplayPublisher', () => {
  const route = {
    from: '/odom', to: '/replay/odometry/filtered', originTo: '/replay/odometry/origin', type: 'nav_msgs/Odometry',
  } as const;

  function publisherFor() {
    const sink = new RecordingSink();
    const publisher = new ReplayPublisher(sink, [route]);
    publisher.load([{ topic: '/other', msg: 0 }, { topic: '/odom', msg: 1 }, { topic: '/odom', msg: 2 }]);
    return { sink, publisher };
  }

  it('녹화를 열면 첫 위치를 출발점으로 보낸다', () => {
    expect(publisherFor().sink.sent).toEqual([['/replay/odometry/origin', 1]]);
  });

  it('다시 보낼 때는 출발점과 마지막 값, 뒤로 옮기면 마지막 값은 버린다', () => {
    const { sink, publisher } = publisherFor();
    publisher.forward('/odom', 2);
    sink.sent.length = 0;
    publisher.resend();
    publisher.rewind();
    publisher.resend();

    expect(sink.sent).toEqual([
      ['/replay/odometry/origin', 1], ['/replay/odometry/filtered', 2], ['/replay/odometry/origin', 1],
    ]);
  });
});

describe('ReplaySource', () => {
  it('밖으로 아무것도 보내지 않는다', () => {
    expect(new ReplaySource().publish()).toBe(false);
  });
});

describe('재현 화면', () => {
  const run: RunMeta = {
    id: 'r', startedAt: 0, endedAt: 40_000, cardId: null, result: 'estop', events: [{ t: 20_000, label: '비상 정지' }], gaps: false,
  };
  const noop = () => undefined;

  it('고르기 전에는 재생 버튼이 없다', () => {
    const html = renderToStaticMarkup(
      <ReplayBarView run={null} position={0} playing={false} onExit={noop} onToggle={noop} onSeek={noop} />,
    );

    expect(html).toContain('실시간으로 돌아가기');
    expect(html).not.toContain('재생');
  });

  it('고른 실행의 결과·사건·길이를 보여 준다', () => {
    const html = renderToStaticMarkup(
      <ReplayBarView run={run} position={0} playing={false} onExit={noop} onToggle={noop} onSeek={noop} />,
    );

    ['비상 정지', '00:20.0', '00:40.0', 'type="range"'].forEach((text) => expect(html).toContain(text));
  });

  it('기록이 없으면 없다고 알려 준다', () => {
    const html = renderToStaticMarkup(<RunListView runs={[]} selected={null} loading={false} error={null} onOpen={noop} />);

    expect(html).toContain('아직 녹화한 실행이 없어요');
  });
});
