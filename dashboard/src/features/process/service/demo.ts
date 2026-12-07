/*
 * 로봇 없이 화면을 확인하는 가짜 신호 (?demo=packFail).
 * 안전 규칙: 비상 정지는 데모 중에도 실제 서버로 보내고, 해제·이동 명령은 실제로 보내지 않습니다.
 */
import type { Clock } from '../../../shared/lib/clock';
import { Store } from '../../../shared/lib/Store';
import {
  browserTimers, type ConnectionState, type Timers, type TopicHandler, type TopicSink, type TopicSource, type TopicSubscription,
} from '../../../shared/rosbridge';
import type { EventCode, OperatorCommand } from '../domain/events';
import type { ReceptionTopic } from '../domain/reception';
import type { EstopResult, SafetyServer } from './MainServerClient';

/** 데모의 디지털트윈 상태 (?demo=normal&twin=warn). cut 은 FR5 입력이 끊긴 상황 */
export const DEMO_TWINS = {
  ok: {
    latency_ms_max_2s: 60, latency_mode: 'absolute', joint_err_moving_max_deg: 1.1,
    joint_err_deg: [0.2, 1.1, 0.8, 0.3, 0.1, 0.1], input_age_s: { fr5_joint: 0.05, gripper: 0.1, limo: 0.03 },
  },
  warn: {
    latency_ms_max_2s: 140, latency_mode: 'absolute', joint_err_moving_max_deg: 2.4,
    joint_err_deg: [0.4, 2.4, 1.7, 0.6, 0.2, 0.2], input_age_s: { fr5_joint: 0.14, gripper: 0.18, limo: 0.04 },
  },
  cut: {
    latency_ms_max_2s: null, latency_mode: 'absolute', joint_err_moving_max_deg: null,
    joint_err_deg: null, input_age_s: { fr5_joint: 3.2, gripper: 3.1, limo: 0.03 },
  },
} as const;

export type DemoTwinName = keyof typeof DEMO_TWINS;

export function demoTwinName(search: string): DemoTwinName {
  const name = new URLSearchParams(search).get('twin');
  return name === 'warn' || name === 'cut' ? name : 'ok';
}

type Body = { readonly code: EventCode } & Readonly<Record<string, unknown>>;

const codes = (...list: readonly EventCode[]): Body[] => list.map((code) => ({ code }));

// 과일은 로봇 카드 파일의 card_17_b 첫째 줄(손잡이 쪽부터)입니다.
const LINE = ['blueberry', 'lemon', 'starfruit', 'grape', 'pineapple'] as const;
const KITTED: Body[] = [
  ...codes('OPERATOR_START', 'CARD_PARSED'),
  // 넣는 칸은 로봇의 slot_plan 과 같습니다: 블루베리는 3번 칸, 나머지는 빈 칸을 앞에서부터.
  ...LINE.map((fruit, i): Body => ({ code: 'ITEM_PACKED', fruit, slot: [3, 1, 2, 4, 5][i] })),
  ...codes('KITTING_DONE', 'PACKING'),
];
const DELIVERED: Body[] = [...KITTED, { code: 'PACK_OK', gap_mm: 3.2, tilt_deg: 1.1 }, ...codes('LOADED', 'DRIVING')];
const OPENED: Body[] = [...DELIVERED, { code: 'ARRIVED', stop_error_m: 0.03 }, { code: 'LID_OPEN' }];
const RETRY: Body[] = [{ code: 'PACK_CHECK_FAIL', gap_mm: 6.1 }, { code: 'PACK_RETRY', gap_mm: 6.1, retry: 1 }];

/** 데모에서 인식한 것으로 보내는 카드 */
export const DEMO_CARD = 'card_17_b';

export const DEMO_SCENARIOS = {
  idle: [],
  normal: KITTED,
  packRetry: [...KITTED, ...RETRY],
  packFail: [...KITTED, ...RETRY, { code: 'PACK_FAIL', gap_mm: 6.1, retry: 3 }],
  person: [...DELIVERED, { code: 'PERSON_STOP' }],
  match: [...OPENED, { code: 'MATCH_FAIL', fruit: 'starfruit', item_no: 3 }],
  skewer: [...OPENED, ...codes('MATCH_OK', 'SKEWERING'), { code: 'ITEM_SKEWERED', fruit: 'blueberry' }],
  paused: [...KITTED, { code: 'OPERATOR_PAUSE' }],
  estop: [...KITTED, { code: 'ESTOP_BUTTON' }],
  done: [...OPENED, ...codes('MATCH_OK', 'SKEWERING', 'ALL_SKEWERED', 'DONE')],
} satisfies Record<string, readonly Body[]>;

export type DemoName = keyof typeof DEMO_SCENARIOS;

/**
 * 주소에 demo 가 없으면 null. 이름을 잘못 적어도 실제 연결로 넘어가지 않고 대기 데모가 됩니다.
 */
export function demoName(search: string): DemoName | null {
  const name = new URLSearchParams(search).get('demo');
  if (name === null) return null;
  return Object.prototype.hasOwnProperty.call(DEMO_SCENARIOS, name) ? (name as DemoName) : 'idle';
}

const REPLIES: Readonly<Record<OperatorCommand, readonly EventCode[]>> = {
  START: ['OPERATOR_START'],
  PAUSE: ['OPERATOR_PAUSE'],
  RESUME: ['OPERATOR_RESUME'],
  ACK_PACK_CHECK: ['PACKING'],
  ACK_MATCH: ['MATCH_OK'],
  ACK_COLLECTED: [],
};

/** 데모에서 지난 사건 하나 사이의 간격 */
export const DEMO_EVENT_GAP_MS = 30_000;

/** 지난 시각을 잠깐 가리킬 수 있는 시계 */
export class DemoClock implements Clock {
  private behindMs = 0;

  constructor(private readonly base: Clock) {}

  now(): number {
    return this.base.now() - this.behindMs;
  }

  rewind(ms: number): void {
    this.behindMs = ms;
  }
}

/** 보내는 곳이 없는 토픽은 데모에서도 보내지 않습니다. */
const DEMO_SILENT = ['/arm_status'];

/** rosbridge 대신 끼우는 가짜 로봇 */
export class DemoRobot implements TopicSource, TopicSink {
  static readonly REPLY_MS = 500;
  static readonly TWIN_PERIOD_MS = 500;
  static readonly HEARTBEAT_MS = 200;
  static readonly CAMERA_FRAME_MS = 100;

  readonly state = new Store<ConnectionState>('open');
  private readonly handlers = new Map<TopicHandler, string>();

  constructor(
    private readonly topics: { readonly state: string; readonly command: string; readonly card: string; readonly twin: string },
    private readonly timers: Timers = browserTimers,
  ) {}

  subscribe(subscription: TopicSubscription, handler: TopicHandler): () => void {
    this.handlers.set(handler, subscription.topic);
    return () => {
      this.handlers.delete(handler);
    };
  }

  advertise(): void {}

  publish(topic: string, message: unknown): boolean {
    const command = (message as { data?: string }).data as OperatorCommand;
    if (topic === this.topics.command && command in REPLIES) {
      this.timers.after(DemoRobot.REPLY_MS, () => {
        REPLIES[command].forEach((code) => this.emit({ code }));
        if (command === 'START') this.showCard();
      });
    }
    return true;
  }

  /** clock 을 주면 사건들이 일정한 간격으로 지나온 것처럼 보냅니다. */
  play(name: DemoName, clock?: DemoClock): void {
    const bodies: readonly Body[] = DEMO_SCENARIOS[name];
    bodies.forEach((body, i) => {
      clock?.rewind((bodies.length - i) * DEMO_EVENT_GAP_MS);
      this.emit(body);
    });
    clock?.rewind(0);
    if (name !== 'idle') this.showCard();
  }

  /** Unity 처럼 2 Hz 로 동기화 값을 보냅니다. 돌려주는 함수를 부르면 멈춥니다. */
  playTwin(name: DemoTwinName): () => void {
    const send = () => this.send(this.topics.twin, { data: JSON.stringify(DEMO_TWINS[name]) });
    send();
    return this.timers.every(DemoRobot.TWIN_PERIOD_MS, send);
  }

  /** 수신 상태 확인용 빈 메시지. twin 이 cut 이면 FR5 쪽을 끊어 둡니다. */
  playHeartbeats(topics: readonly ReceptionTopic[], twin: DemoTwinName): () => void {
    const sending = topics.filter(({ name }) =>
      !DEMO_SILENT.includes(name) && !(twin === 'cut' && name.startsWith('/fr5/')));
    // 사건·카드 토픽과 겹치지 않아 빈 메시지를 보내도 상태가 바뀌지 않습니다.
    const send = () => sending.forEach(({ name }) => this.send(name, {}));
    send();
    return this.timers.every(DemoRobot.HEARTBEAT_MS, send);
  }

  /** FR5 카메라가 10 fps 로 도는 것처럼 보냅니다 (내용은 세지 않으므로 빈 메시지). twin 이 cut 이면 보내지 않습니다. */
  playCameraFrames(topic: string, twin: DemoTwinName): () => void {
    if (twin === 'cut') return () => undefined;
    return this.timers.every(DemoRobot.CAMERA_FRAME_MS, () => this.send(topic, {}));
  }

  /** 선이 좌우로 조금씩 흔들리고 인식이 도는 것처럼 보냅니다. */
  playMetrics(lineTopic: string, healthTopic: string): () => void {
    let count = 0;
    const send = () => {
      const wave = Math.sin(count / 5);
      this.send(lineTopic, { found: true, error: 0.3 * wave, fail_ratio: 0 });
      this.send(healthTopic, { rate_hz: 10, latency_ms: 80 + 20 * wave, mock: true });
      count += 1;
    };
    send();
    return this.timers.every(DemoRobot.HEARTBEAT_MS, send);
  }

  private showCard(): void {
    this.send(this.topics.card, { card_id: DEMO_CARD });
  }

  private emit(body: Body): void {
    this.send(this.topics.state, { data: JSON.stringify(body) });
  }

  private send(to: string, message: unknown): void {
    this.handlers.forEach((topic, handler) => {
      if (topic === to) handler(message);
    });
  }
}

export class DemoSafetyServer implements SafetyServer {
  constructor(private readonly real: SafetyServer) {}

  async emergencyStop(): Promise<EstopResult> {
    // 데모 주소를 연 채 실제 공정을 보고 있을 수 있으므로 정지는 항상 보냅니다.
    void this.real.emergencyStop().catch(() => undefined);
    return { estop: true };
  }

  async reset(): Promise<EstopResult> {
    return { estop: false };
  }

  async status(): Promise<EstopResult> {
    return { estop: false };
  }
}
