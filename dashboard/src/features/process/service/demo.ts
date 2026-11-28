/*
 * 로봇 없이 화면을 확인하는 가짜 신호 (?demo=packFail).
 * 안전 규칙: 비상 정지는 데모 중에도 실제 서버로 보내고, 해제·이동 명령은 실제로 보내지 않습니다.
 */
import { Store } from '../../../shared/lib/Store';
import {
  browserTimers, type ConnectionState, type Timers, type TopicHandler, type TopicSink, type TopicSource, type TopicSubscription,
} from '../../../shared/rosbridge';
import type { EventCode, OperatorCommand } from '../domain/events';
import type { EstopResult, SafetyServer } from './MainServerClient';

type Body = { readonly code: EventCode } & Readonly<Record<string, unknown>>;

const codes = (...list: readonly EventCode[]): Body[] => list.map((code) => ({ code }));

// 과일은 로봇 카드 파일의 card_17_b 첫째 줄(손잡이 쪽부터)입니다.
const LINE = ['blueberry', 'lemon', 'starfruit', 'grape', 'pineapple'] as const;
const KITTED: Body[] = [
  ...codes('OPERATOR_START', 'CARD_PARSED'),
  ...LINE.map((fruit): Body => ({ code: 'ITEM_PACKED', fruit })),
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

/** rosbridge 대신 끼우는 가짜 로봇 */
export class DemoRobot implements TopicSource, TopicSink {
  static readonly REPLY_MS = 500;

  readonly state = new Store<ConnectionState>('open');
  private readonly handlers = new Map<TopicHandler, string>();

  constructor(
    private readonly topics: { readonly state: string; readonly command: string; readonly card: string },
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

  play(name: DemoName): void {
    DEMO_SCENARIOS[name].forEach((body) => this.emit(body));
    if (name !== 'idle') this.showCard();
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
