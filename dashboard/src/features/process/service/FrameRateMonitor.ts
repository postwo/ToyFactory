import { systemClock, type Clock } from '../../../shared/lib/clock';
import { Store } from '../../../shared/lib/Store';
import { browserTimers, type Timers, type TopicSource } from '../../../shared/rosbridge';
import { FRAME_RATE, frameRate, type FrameRate } from '../domain/frameRate';
import { TREND_WINDOW_MS, type TrendPoint } from './TwinMonitor';

const REFRESH_MS = 500;

export interface FrameRateSnapshot extends FrameRate {
  /** 그래프의 오른쪽 끝 시각 */
  readonly now: number;
  readonly trend: readonly TrendPoint[];
}

/** 토픽 하나의 도착 속도를 재고 최근 1분의 추이를 보관합니다. 내용은 읽지 않습니다. */
export class FrameRateMonitor {
  readonly snapshot: Store<FrameRateSnapshot>;

  private times: number[] = [];
  private cleanups: Array<() => void> = [];

  constructor(
    private readonly source: TopicSource,
    private readonly topic: string,
    private readonly clock: Clock = systemClock,
    private readonly timers: Timers = browserTimers,
  ) {
    this.snapshot = new Store<FrameRateSnapshot>({ state: 'waiting', fps: null, now: clock.now(), trend: [] });
  }

  start(): void {
    if (this.cleanups.length) return;
    // 속도를 세는 것이므로 간격 제한을 두면 안 됩니다.
    const subscription = { topic: this.topic, type: 'sensor_msgs/CompressedImage', throttleMs: 0 };
    this.cleanups = [
      this.source.subscribe(subscription, () => this.receive()),
      this.timers.every(REFRESH_MS, () => this.refresh()),
    ];
  }

  stop(): void {
    this.cleanups.forEach((cleanup) => cleanup());
    this.cleanups = [];
  }

  refresh(): void {
    const now = this.clock.now();
    const rate = frameRate(this.times, now);
    const trend = [...this.snapshot.getSnapshot().trend, { time: now, value: rate.fps }]
      .filter((point) => now - point.time <= TREND_WINDOW_MS);
    this.snapshot.set({ ...rate, now, trend });
  }

  private receive(): void {
    const now = this.clock.now();
    this.times.push(now);
    // 마지막 값은 끊김 판정에 필요해 남기고, 창보다 오래된 것만 버립니다.
    while (this.times.length > 1 && now - this.times[0]! > FRAME_RATE.windowMs) this.times.shift();
  }
}
