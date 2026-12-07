import type { SessionSaved } from '../../../shared/lib/SessionSaved';
import { Store, type ReadableStore } from '../../../shared/lib/Store';
import type { Timers } from '../../../shared/rosbridge';
import type { FruitId } from '../domain/events';
import { isFruitList, remember, skewerOrder } from '../domain/sequence';

/** 카드를 읽은 동안 메인 서버의 꼬챙이 주문 순서를 따라 읽습니다. 카드가 지워지거나 바뀌면 순서도 지웁니다. */
export class OrderSequence {
  static readonly INTERVAL_MS = 1500;

  /** 이번 카드에서 알게 된 라운드별 순서 */
  readonly fruits: Store<readonly (readonly FruitId[])[]>;

  private cleanups: Array<() => void> = [];
  private followed: string | null = null;
  private card: string | null;
  private busy = false;
  private generation = 0;

  constructor(
    private readonly list: () => Promise<unknown>,
    private readonly cardId: ReadableStore<string | null>,
    private readonly timers: Timers,
    saved?: SessionSaved<readonly (readonly FruitId[])[]>,
  ) {
    this.card = cardId.getSnapshot();
    const valid = (v: unknown) => Array.isArray(v) && v.every(isFruitList);
    this.fruits = new Store<readonly (readonly FruitId[])[]>(this.card === null ? [] : saved?.load(valid) ?? []);
    if (saved) this.fruits.subscribe(() => saved.save(this.fruits.getSnapshot()));
  }

  start(): void {
    if (this.cleanups.length) return;
    this.cleanups = [
      this.cardId.subscribe(() => this.follow()),
      this.timers.every(OrderSequence.INTERVAL_MS, () => void this.refresh()),
    ];
    this.follow();
  }

  stop(): void {
    this.cleanups.forEach((cleanup) => cleanup());
    this.cleanups = [];
  }

  async refresh(): Promise<void> {
    if (this.busy || this.cardId.getSnapshot() === null) return;
    this.busy = true;
    const generation = this.generation;
    try {
      const order = skewerOrder(await this.list(), this.followed);
      if (order && generation === this.generation) {
        this.followed = order.id;
        const next = remember(this.fruits.getSnapshot(), order.fruits);
        if (next !== this.fruits.getSnapshot()) this.fruits.set(next);
      }
    } catch {
      /* 서버에 닿지 않으면 마지막으로 안 순서를 그대로 둡니다. */
    } finally {
      this.busy = false;
    }
  }

  private follow(): void {
    const next = this.cardId.getSnapshot();
    if (next === this.card) return;
    this.card = next;
    this.generation += 1;
    this.followed = null;
    if (this.fruits.getSnapshot().length) this.fruits.set([]);
  }
}
