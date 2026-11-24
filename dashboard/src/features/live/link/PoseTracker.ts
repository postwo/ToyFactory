import type { RobotPlacement } from './RobotPlacement';

export interface TrackerOptions {
  readonly staleMs: number;
  readonly maxExtrapolateMs: number;
}

interface Sample {
  readonly placement: RobotPlacement;
  readonly timeMs: number;
}

const wrapAngle = (angle: number): number => Math.atan2(Math.sin(angle), Math.cos(angle));

/**
 * 받은 위치를 기억해 두었다가 프레임마다 "지금" 위치를 돌려줍니다.
 * 새 값 사이에는 마지막 두 값으로 구한 속도로 이어 그려 끊겨 보이지 않게 하고,
 * 오래 안 오면 null 을 돌려 시뮬레이션으로 되돌아가게 합니다. 시간은 밖에서 넣어 주므로 시계에 의존하지 않습니다.
 */
export class PoseTracker {
  private previous: Sample | null = null;
  private latest: Sample | null = null;

  constructor(private readonly options: TrackerOptions) {}

  push(placement: RobotPlacement, timeMs: number): void {
    this.previous = this.latest;
    this.latest = { placement, timeMs };
  }

  reset(): void {
    this.previous = this.latest = null;
  }

  /** 마지막 수신 후 경과 시간(ms). 아직 받은 적이 없으면 null */
  ageMs(nowMs: number): number | null {
    return this.latest ? nowMs - this.latest.timeMs : null;
  }

  current(nowMs: number): RobotPlacement | null {
    const latest = this.latest;
    if (!latest || nowMs - latest.timeMs > this.options.staleMs) return null;
    const previous = this.previous;
    const span = previous ? latest.timeMs - previous.timeMs : 0;
    if (!previous || span <= 0) return latest.placement;

    const ahead = Math.min(Math.max(nowMs - latest.timeMs, 0), this.options.maxExtrapolateMs) / span;
    const [x0, y0] = previous.placement.at, [x1, y1] = latest.placement.at;
    const turn = wrapAngle(latest.placement.heading - previous.placement.heading);
    return {
      at: [x1 + (x1 - x0) * ahead, y1 + (y1 - y0) * ahead],
      heading: latest.placement.heading + turn * ahead,
    };
  }
}
