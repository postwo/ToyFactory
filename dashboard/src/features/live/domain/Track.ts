import type { Vec2 } from '../../../shared/lib/math';

/**
 * 직선 두 개와 반원 두 개로 된 경기장 모양 라인.
 * s ∈ [0, 1) 로 위치를 나타내며 s = 0 이 왼쪽 끝(1 창고), s = 0.5 가 오른쪽 끝(2 하역)입니다.
 */
export class Track {
  readonly perimeter: number;

  constructor(
    readonly cx: number,
    readonly cy: number,
    readonly straight: number,
    readonly radius: number,
  ) {
    this.perimeter = 2 * straight + 2 * Math.PI * radius;
  }

  pointAt(s: number): Vec2 {
    const { radius: r, straight: L, perimeter: P, cx, cy } = this;
    const quarter = (Math.PI * r) / 2;
    let d = (((s % 1) + 1) % 1) * P;
    let mirrored = false;
    if (d > P / 2) {
      d = P - d;
      mirrored = true;
    }
    const leftX = cx - L / 2, rightX = cx + L / 2;
    let x: number, y: number;
    if (d <= quarter) {
      const a = Math.PI - d / r;
      x = leftX + r * Math.cos(a);
      y = cy - r * Math.sin(a);
    } else if (d <= quarter + L) {
      x = leftX + (d - quarter);
      y = cy - r;
    } else {
      const a = Math.PI / 2 - (d - quarter - L) / r;
      x = rightX + r * Math.cos(a);
      y = cy - r * Math.sin(a);
    }
    return [x, mirrored ? 2 * cy - y : y];
  }

  headingAt(s: number, ds = 0.003): number {
    const a = this.pointAt(s), b = this.pointAt(s + ds);
    return Math.atan2(b[1] - a[1], b[0] - a[0]);
  }

  sample(from: number, to: number, steps: number): Vec2[] {
    return Array.from({ length: steps + 1 }, (_, i) => this.pointAt(from + ((to - from) * i) / steps));
  }
}
