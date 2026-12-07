import type { SessionSaved } from '../../../shared/lib/SessionSaved';
import { Store } from '../../../shared/lib/Store';
import type { TopicSource } from '../../../shared/rosbridge';
import { parseCardMessage } from '../domain/cards';
import type { ProcessState } from '../domain/processState';
import type { ProcessStore } from './ProcessStore';

/**
 * 마지막으로 인식한 카드 이름을 보관합니다. 새 실행이 시작되거나 대기로 돌아가면 지웁니다.
 * 카드 토픽(/perception/card_order)이나 /state_event 의 CARD_PARSED(card_id) 중 먼저 온 것을 씁니다.
 * (2026-12-02: 카드 인식 노드는 도메인 87 에 발행하고 서버 도메인 1 로는 넘어오지 않았다)
 */
export class CardStore {
  static readonly MESSAGE_TYPE = 'glr_interfaces/CardOrder';

  readonly cardId: Store<string | null>;

  private cleanups: Array<() => void> = [];
  private previous: ProcessState;

  constructor(
    private readonly source: TopicSource,
    private readonly topic: string,
    private readonly process: ProcessStore,
    /** 있으면 새로고침 전에 읽은 카드를 이어 보여 줍니다. */
    saved?: SessionSaved<string | null>,
  ) {
    this.cardId = new Store<string | null>(saved?.load((v) => typeof v === 'string') ?? null);
    if (saved) this.cardId.subscribe(() => saved.save(this.cardId.getSnapshot()));
    this.previous = process.snapshot.getSnapshot().process;
  }

  start(): void {
    if (this.cleanups.length) return;
    const subscription = { topic: this.topic, type: CardStore.MESSAGE_TYPE, throttleMs: 0 };
    this.cleanups = [
      this.source.subscribe(subscription, (message) => this.found(parseCardMessage(message))),
      this.process.onEvent((event) => {
        if (event.code === 'CARD_PARSED') this.found(event.cardId ?? null);
      }),
      this.process.snapshot.subscribe(() => this.follow(this.process.snapshot.getSnapshot().process)),
    ];
  }

  stop(): void {
    this.cleanups.forEach((cleanup) => cleanup());
    this.cleanups = [];
  }

  private found(id: string | null): void {
    if (id && id !== this.cardId.getSnapshot()) this.cardId.set(id);
  }

  /** 지난 주문의 카드가 다음 주문의 것처럼 보이지 않게 합니다. */
  private follow(next: ProcessState): void {
    const { mode, startedAt } = this.previous;
    this.previous = next;
    const backToIdle = mode !== 'IDLE' && next.mode === 'IDLE';
    const newRun = startedAt !== null && next.startedAt !== null && next.startedAt !== startedAt;
    if (backToIdle || newRun) this.cardId.set(null);
  }
}
