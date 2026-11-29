import { systemClock, type Clock } from '../../../shared/lib/clock';
import { Store } from '../../../shared/lib/Store';
import { browserTimers, type Timers, type TopicSource, type TopicSubscription } from '../../../shared/rosbridge';
import type { MetricReading } from '../domain/metrics';
import { TREND_WINDOW_MS, type TrendPoint } from './TwinMonitor';

const REFRESH_MS = 250;

export interface MetricSnapshot extends MetricReading {
  /** 그래프의 오른쪽 끝 시각 */
  readonly now: number;
  readonly trend: readonly TrendPoint[];
}

/** 메시지를 읽는 법과 판단하는 법 */
export interface MetricRule<T> {
  readonly parse: (message: unknown) => T | null;
  readonly read: (sample: T | null, ageMs: number) => MetricReading;
}

/** 토픽 하나에서 지표 하나를 뽑아 마지막 값과 최근 1분의 추이를 보관합니다. */
export class MetricMonitor<T> {
  readonly snapshot: Store<MetricSnapshot>;

  private sample: T | null = null;
  private receivedAt = 0;
  private trend: TrendPoint[] = [];
  private cleanups: Array<() => void> = [];

  constructor(
    private readonly source: TopicSource,
    private readonly subscription: TopicSubscription,
    private readonly rule: MetricRule<T>,
    private readonly clock: Clock = systemClock,
    private readonly timers: Timers = browserTimers,
  ) {
    this.snapshot = new Store<MetricSnapshot>({ ...rule.read(null, 0), now: clock.now(), trend: [] });
  }

  start(): void {
    if (this.cleanups.length) return;
    this.cleanups = [
      this.source.subscribe(this.subscription, (message) => this.receive(message)),
      // 끊긴 것은 메시지로 알 수 없어 시간으로 다시 판단합니다.
      this.timers.every(REFRESH_MS, () => this.refresh()),
    ];
  }

  stop(): void {
    this.cleanups.forEach((cleanup) => cleanup());
    this.cleanups = [];
  }

  refresh(): void {
    const now = this.clock.now();
    this.trend = this.trend.filter((point) => now - point.time <= TREND_WINDOW_MS);
    this.snapshot.set({ ...this.rule.read(this.sample, now - this.receivedAt), now, trend: this.trend });
  }

  private receive(message: unknown): void {
    const sample = this.rule.parse(message);
    if (sample === null) return;
    this.sample = sample;
    this.receivedAt = this.clock.now();
    this.trend = [...this.trend, { time: this.receivedAt, value: this.rule.read(sample, 0).value }];
    this.refresh();
  }
}
