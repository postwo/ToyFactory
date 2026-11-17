import type { Vec2 } from '../lib/math';

/** 미터 단위 월드 좌표를 캔버스 픽셀 좌표로 바꿉니다. flipY 면 위쪽이 +y 입니다. */
export class Viewport {
  constructor(
    readonly scale: number,
    private readonly originX: number,
    private readonly originY: number,
    private readonly flipY = false,
  ) {}

  x(meters: number): number {
    return this.originX + meters * this.scale;
  }

  y(meters: number): number {
    return this.flipY ? this.originY - meters * this.scale : this.originY + meters * this.scale;
  }

  point(p: Vec2): Vec2 {
    return [this.x(p[0]), this.y(p[1])];
  }

  len(meters: number): number {
    return meters * this.scale;
  }
}
