import type { ProcessConfig } from '../../../config/env';
import { systemClock, type Clock } from '../../../shared/lib/clock';
import { browserTimers, type Timers, type TopicSink, type TopicSource } from '../../../shared/rosbridge';
import { CardStore } from './CardStore';
import { DemoRobot, demoName, DemoSafetyServer, type DemoName } from './demo';
import { MainServerClient, type SafetyServer } from './MainServerClient';
import { MotionMonitor } from './MotionMonitor';
import { OperatorCommander } from './OperatorCommander';
import { ProcessStore } from './ProcessStore';
import { SafetyController } from './SafetyController';

export interface ProcessServices {
  /** 데모가 아니면 null */
  readonly demo: DemoName | null;
  readonly store: ProcessStore;
  readonly commander: OperatorCommander;
  readonly safety: SafetyController;
  readonly motion: MotionMonitor;
  readonly card: CardStore;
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
}

/** 공정 관제에 필요한 객체를 한곳에서 조립합니다. */
export function createProcessServices({
  config, rosbridge, search, server, clock = systemClock, timers = browserTimers,
}: ProcessDependencies): ProcessServices {
  const demo = demoName(search);
  const robot = demo === null ? null : new DemoRobot({ state: config.stateTopic, command: config.commandTopic, card: config.cardTopic }, timers);
  const transport = robot ?? rosbridge;
  const realServer = server ?? new MainServerClient(config.mainServerPath, config.requestTimeoutMs);

  const store = new ProcessStore(transport, config.stateTopic, clock);
  const commander = new OperatorCommander(transport, config.commandTopic, store, config.commandTimeoutMs, timers);
  const safety = new SafetyController(demo === null ? realServer : new DemoSafetyServer(realServer), store);
  // 정지 확인은 데모에서도 실제 로봇의 값을 봅니다.
  const motion = new MotionMonitor(rosbridge, { odometry: config.odometryTopic, joints: config.jointStatesTopic }, clock, timers);

  const card = new CardStore(transport, config.cardTopic, store);

  return {
    demo,
    store,
    commander,
    safety,
    motion,
    card,
    clock,
    start() {
      store.start();
      card.start();
      motion.start();
      if (demo === null) void safety.sync();
      else robot?.play(demo);
    },
    dispose() {
      store.stop();
      card.stop();
      motion.stop();
      commander.dispose();
    },
  };
}
