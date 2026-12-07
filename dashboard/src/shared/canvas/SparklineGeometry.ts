import { clamp, type Vec2 } from '../lib/math';

/** 100 × 30 viewBox 안에 값 이력을 선 그래프 경로로 바꿉니다. */
export class SparklineGeometry {
  static readonly WIDTH = 100;
  static readonly HEIGHT = 30;
  private static readonly TOP = 2;
  private static readonly BOTTOM = 28;

  constructor(private readonly min: number, private readonly max: number) {}

  points(values: readonly number[]): Vec2[] {
    const n = values.length, span = SparklineGeometry.BOTTOM - SparklineGeometry.TOP;
    return values.map((v, i) => [
      (i / (n - 1)) * SparklineGeometry.WIDTH,
      SparklineGeometry.BOTTOM - ((clamp(v, this.min, this.max) - this.min) / (this.max - this.min)) * span,
    ]);
  }

  line(points: readonly Vec2[]): string {
    return 'M' + points.map((p) => `${p[0].toFixed(1)} ${p[1].toFixed(1)}`).join(' L');
  }

  area(points: readonly Vec2[]): string {
    const { WIDTH, HEIGHT } = SparklineGeometry;
    return `${this.line(points)} L${WIDTH} ${HEIGHT} L0 ${HEIGHT} Z`;
  }
}
