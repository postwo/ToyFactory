import { systemClock, type Clock } from '../../../shared/lib/clock';
import { Store } from '../../../shared/lib/Store';
import { browserTimers, type Timers, type TopicSource } from '../../../shared/rosbridge';
import type { EventCode } from '../domain/events';
import { judgeTwin, parseTwinMetrics, type TwinSample, type TwinState, type TwinVerdict } from '../domain/twin';

export interface TrendPoint {
  /** 받은 시각(ms) */
  readonly time: number;
  readonly value: number | null;
}

export interface TwinSnapshot {
  /** 그래프의 오른쪽 끝 시각 */
  readonly now: number;
  readonly sample: TwinSample | null;
  readonly verdict: TwinVerdict;
  readonly latency: readonly TrendPoint[];
  readonly jointError: readonly TrendPoint[];
}

export interface EventRecorder {
  record(code: EventCode): void;
}

export const TREND_WINDOW_MS = 60_000;

/** 기준값 근처에서 오르내릴 때 같은 기록이 로그를 채우지 않게 하는 간격 */
export const TWIN_LOG_REPEAT_MS = 10_000;

const REFRESH_MS = 250;

const LOG_CODE: Partial<Readonly<Record<TwinState, EventCode>>> = { warn: 'TWIN_LAG', stale: 'TWIN_STALE' };

/** /twin/metrics 를 받아 판정하고, 최근 1분의 추이를 보관합니다. */
export class TwinMonitor {
  readonly snapshot: Store<TwinSnapshot>;

  private readonly logged = new Map<EventCode, number>();
  private cleanups: Array<() => void> = [];

  constructor(
    private readonly source: TopicSource,
    private readonly topic: string,
    private readonly recorder: EventRecorder,
    private readonly clock: Clock = systemClock,
    private readonly timers: Timers = browserTimers,
  ) {
    const now = clock.now();
    this.snapshot = new Store<TwinSnapshot>({ now, sample: null, verdict: judgeTwin(null, now), latency: [], jointError: [] });
  }

  start(): void {
    if (this.cleanups.length) return;
    const subscription = { topic: this.topic, type: 'std_msgs/String', throttleMs: 0 };
    this.cleanups = [
      this.source.subscribe(subscription, (message) => this.receive(message)),
      // 메시지가 끊긴 것은 메시지로 알 수 없어 시간으로 다시 판정합니다.
      this.timers.every(REFRESH_MS, () => this.refresh()),
    ];
  }

  stop(): void {
    this.cleanups.forEach((cleanup) => cleanup());
    this.cleanups = [];
  }

  refresh(): void {
    this.publish(this.snapshot.getSnapshot());
  }

  private receive(message: unknown): void {
    const metrics = parseTwinMetrics(message);
    if (!metrics) return;
    const time = this.clock.now();
    const previous = this.snapshot.getSnapshot();
    this.publish({
      ...previous,
      sample: { metrics, receivedAt: time },
      latency: [...previous.latency, { time, value: metrics.latencyMs }],
      jointError: [...previous.jointError, { time, value: metrics.jointErrorMaxDeg }],
    });
  }

  private publish(next: TwinSnapshot): void {
    const now = this.clock.now();
    const recent = (points: readonly TrendPoint[]) => points.filter((point) => now - point.time <= TREND_WINDOW_MS);
    const verdict = judgeTwin(next.sample, now);
    const previousState = this.snapshot.getSnapshot().verdict.state;
    this.snapshot.set({ ...next, now, verdict, latency: recent(next.latency), jointError: recent(next.jointError) });
    if (verdict.state !== previousState) this.log(verdict.state, now);
  }

  private log(state: TwinState, now: number): void {
    const code = LOG_CODE[state];
    if (!code) return;
    const last = this.logged.get(code);
    if (last !== undefined && now - last < TWIN_LOG_REPEAT_MS) return;
    this.logged.set(code, now);
    this.recorder.record(code);
  }
}
