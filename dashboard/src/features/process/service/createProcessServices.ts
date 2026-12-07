import type { ProcessConfig } from '../../../config/env';
import { systemClock, type Clock } from '../../../shared/lib/clock';
import { SessionSaved, type KeyValueStorage } from '../../../shared/lib/SessionSaved';
import {
  latencyReading, lineReading, parseHealth, parseLineError, type HealthSample, type LineSample,
} from '../domain/metrics';
import { receptionTopics } from '../domain/reception';
import { browserTimers, type Timers, type TopicSink, type TopicSource } from '../../../shared/rosbridge';
import { CardStore } from './CardStore';
import { DemoClock, DemoRobot, demoName, DemoSafetyServer, demoTwinName, type DemoName } from './demo';
import { FrameRateMonitor } from './FrameRateMonitor';
import { MetricMonitor } from './MetricMonitor';
import { MainServerClient, type SafetyServer } from './MainServerClient';
import { MotionMonitor } from './MotionMonitor';
import { OrderSequence } from './OrderSequence';
import { OperatorCommander } from './OperatorCommander';
import { PackingReportMonitor } from './PackingReportMonitor';
import { ProcessStore } from './ProcessStore';
import { ReceptionMonitor } from './ReceptionMonitor';
import { SafetyController } from './SafetyController';
import { TimelineRecorder } from './TimelineRecorder';
import { TwinMonitor } from './TwinMonitor';

export interface ProcessServices {
  /** 데모가 아니면 null */
  readonly demo: DemoName | null;
  /** 이 묶음이 신호를 받는 통로(실제 연결 또는 데모) */
  readonly transport: TopicSource & TopicSink;
  /** 재현 화면이면 지금의 실시간 공정, 실시간 화면이면 null */
  readonly liveStore: ProcessStore | null;
  readonly store: ProcessStore;
  readonly commander: OperatorCommander;
  readonly safety: SafetyController;
  readonly motion: MotionMonitor;
  readonly card: CardStore;
  /** 토톡으로 바뀐 것까지 반영한 꼬챙이 순서 */
  readonly sequence: OrderSequence;
  readonly twin: TwinMonitor;
  readonly reception: ReceptionMonitor;
  readonly cameraRate: FrameRateMonitor;
  readonly lineError: MetricMonitor<LineSample>;
  readonly latency: MetricMonitor<HealthSample>;
  readonly timeline: TimelineRecorder;
  /** 경과 시간을 그릴 때도 같은 시계를 씁니다. */
  readonly clock: Clock;
  start(): void;
  dispose(): void;
}

export interface ProcessDependencies {
  readonly config: ProcessConfig;
  /** rosbridge 연결. 시작과 종료는 부르는 쪽이 맡습니다. */
  readonly rosbridge: TopicSource & TopicSink;
  /** 주소의 ? 부분 */
  readonly search: string;
  readonly server?: SafetyServer;
  readonly clock?: Clock;
  readonly timers?: Timers;
  /** 녹화를 다시 보여 주는 묶음이면 true. 새 기록을 만들거나 서버에 묻지 않습니다. */
  readonly replay?: boolean;
  /** 새로고침해도 이어 보여 줄 값을 두는 곳. 재현·데모에서는 쓰지 않습니다. */
  readonly storage?: KeyValueStorage;
}

/** 공정 관제에 필요한 객체를 한곳에서 조립합니다. */
export function createProcessServices({
  config, rosbridge, search, server, clock: baseClock = systemClock, timers = browserTimers, replay = false, storage,
}: ProcessDependencies): ProcessServices {
  const demo = demoName(search);
  // 데모는 지난 사건에 지난 시각을 찍어야 타임라인이 보입니다.
  const demoClock = demo === null ? null : new DemoClock(baseClock);
  const clock: Clock = demoClock ?? baseClock;
  const robot = demo === null ? null : new DemoRobot({ state: config.stateTopic, command: config.commandTopic, card: config.cardTopic, twin: config.twinTopic }, timers);
  const transport = robot ?? rosbridge;
  const realServer = server ?? new MainServerClient(config.mainServerPath, config.requestTimeoutMs);

  const keep = <T,>(name: string) => (storage && !replay && demo === null ? new SessionSaved<T>(storage, name) : undefined);

  const store = new ProcessStore(transport, config.stateTopic, clock, keep('process'));
  // 재현에서는 녹화에 이미 있는 패킹 사건을 다시 만들지 않습니다.
  const packing = replay ? null : new PackingReportMonitor(transport, config.packingReportTopic, store, clock);
  const commander = new OperatorCommander(transport, config.commandTopic, store, config.commandTimeoutMs, timers);
  const safety = new SafetyController(demo === null ? realServer : new DemoSafetyServer(realServer), store);
  // 정지 확인은 데모에서도 실제 로봇의 값을 봅니다.
  const motion = new MotionMonitor(rosbridge, { odometry: config.odometryTopic, joints: config.jointStatesTopic }, clock, timers);

  const card = new CardStore(transport, config.cardTopic, store, keep('card'));
  // 재현·데모에서는 서버의 지금 주문을 섞지 않습니다.
  const orders = new MainServerClient(config.mainServerPath, config.requestTimeoutMs);
  const sequence = new OrderSequence(() => orders.orders(), card.cardId, timers, keep('sequences'));
  // 재현에서는 녹화에 이미 있는 동기화 사건을 다시 만들면 두 번 남습니다.
  const twinLog = replay ? { record: () => undefined } : store;
  const twin = new TwinMonitor(transport, config.twinTopic, twinLog, clock, timers);
  const topics = receptionTopics({
    command: config.commandTopic, jointStates: config.jointStatesTopic, odometry: config.odometryTopic,
    lineError: config.lineErrorTopic,
  });
  const reception = new ReceptionMonitor(transport, topics, clock, timers);
  const timeline = new TimelineRecorder(store, keep('timeline'));
  const cameraRate = new FrameRateMonitor(transport, config.cameraFrameTopic, clock, timers);
  const lineError = new MetricMonitor(
    transport, { topic: config.lineErrorTopic, type: 'limo_msgs/LineError', throttleMs: 100 },
    { parse: parseLineError, read: lineReading }, clock, timers,
  );
  const latency = new MetricMonitor(
    transport, { topic: config.cameraHealthTopic, type: 'glr_interfaces/Health', throttleMs: 0 },
    { parse: parseHealth, read: latencyReading }, clock, timers,
  );
  let stopDemoFeeds: Array<() => void> = [];

  return {
    demo,
    transport,
    liveStore: null,
    store,
    commander,
    safety,
    motion,
    card,
    sequence,
    twin,
    reception,
    timeline,
    cameraRate,
    lineError,
    latency,
    clock,
    start() {
      store.start();
      packing?.start();
      card.start();
      if (demo === null && !replay) sequence.start();
      motion.start();
      twin.start();
      reception.start();
      timeline.start();
      cameraRate.start();
      lineError.start();
      latency.start();
      if (demo === null) {
        if (!replay) void safety.sync();
      } else if (robot) {
        robot.play(demo, demoClock ?? undefined);
        const twinName = demoTwinName(search);
        stopDemoFeeds = [
          robot.playTwin(twinName), robot.playHeartbeats(topics, twinName),
          robot.playCameraFrames(config.cameraFrameTopic, twinName),
          robot.playMetrics(config.lineErrorTopic, config.cameraHealthTopic),
        ];
      }
    },
    dispose() {
      store.stop();
      packing?.stop();
      card.stop();
      sequence.stop();
      motion.stop();
      twin.stop();
      reception.stop();
      timeline.stop();
      cameraRate.stop();
      lineError.stop();
      latency.stop();
      stopDemoFeeds.forEach((stop) => stop());
      stopDemoFeeds = [];
      commander.dispose();
    },
  };
}
