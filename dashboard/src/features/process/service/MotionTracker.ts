/** unknown 값이 없거나 부족함 · moving 움직임 · still 멈춤 */
export type Motion = 'unknown' | 'moving' | 'still';

interface Sample {
  readonly time: number;
  readonly values: readonly number[];
}

/** 최근 구간의 값으로 로봇 하나가 움직이는지 판단합니다. */
export class MotionTracker {
  private samples: Sample[] = [];
  /** 끊기지 않고 값이 들어오기 시작한 시각 */
  private since = 0;

  constructor(
    private readonly isMoving: (window: ReadonlyArray<readonly number[]>) => boolean,
    private readonly windowMs = 1000,
    private readonly staleMs = 1000,
  ) {}

  add(time: number, values: readonly number[]): void {
    const last = this.samples[this.samples.length - 1];
    if (!last || time - last.time > this.staleMs) {
      this.samples = [];
      this.since = time;
    }
    this.samples = [...this.samples.filter((s) => time - s.time <= this.windowMs), { time, values }];
  }

  read(now: number): Motion {
    const last = this.samples[this.samples.length - 1];
    // 값이 끊기면 멈춘 것으로 보지 않습니다.
    if (!last || now - last.time > this.staleMs) return 'unknown';
    if (this.isMoving(this.samples.map((s) => s.values))) return 'moving';
    // 멈춤은 한 구간을 다 지켜본 뒤에만 말합니다.
    return last.time - this.since >= this.windowMs ? 'still' : 'unknown';
  }
}
