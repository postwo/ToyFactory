import { Store } from '../../../shared/lib/Store';
import type { TopicSource } from '../../../shared/rosbridge';
import { parseCardMessage } from '../domain/cards';
import type { ProcessState } from '../domain/processState';
import type { ProcessStore } from './ProcessStore';

/** 마지막으로 인식한 카드 이름을 보관합니다. 새 실행이 시작되거나 대기로 돌아가면 지웁니다. */
export class CardStore {
  static readonly MESSAGE_TYPE = 'glr_interfaces/CardOrder';

  readonly cardId = new Store<string | null>(null);

  private cleanups: Array<() => void> = [];
  private previous: ProcessState;

  constructor(
    private readonly source: TopicSource,
    private readonly topic: string,
    private readonly process: ProcessStore,
  ) {
    this.previous = process.snapshot.getSnapshot().process;
  }

  start(): void {
    if (this.cleanups.length) return;
    const subscription = { topic: this.topic, type: CardStore.MESSAGE_TYPE, throttleMs: 0 };
    this.cleanups = [
      this.source.subscribe(subscription, (message) => {
        const id = parseCardMessage(message);
        if (id && id !== this.cardId.getSnapshot()) this.cardId.set(id);
      }),
      this.process.snapshot.subscribe(() => this.follow(this.process.snapshot.getSnapshot().process)),
    ];
  }

  stop(): void {
    this.cleanups.forEach((cleanup) => cleanup());
    this.cleanups = [];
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
