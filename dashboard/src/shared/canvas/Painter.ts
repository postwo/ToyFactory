import type { Vec2 } from '../lib/math';
import type { FontFamily, Paint, ThemePalette } from '../theme/ThemePalette';

export interface StrokeStyle {
  readonly color: Paint;
  readonly width?: number;
  readonly dash?: readonly number[];
  readonly cap?: CanvasLineCap;
  readonly join?: CanvasLineJoin;
  readonly alpha?: number;
}

export interface TextStyle {
  readonly color?: Paint;
  readonly size?: number;
  readonly weight?: number;
  readonly family?: FontFamily;
  readonly align?: CanvasTextAlign;
  readonly baseline?: CanvasTextBaseline;
}

/**
 * 캔버스 2D 컨텍스트를 감싸 테마 색과 반복되는 도형(상자, 사람, 마커)을 그립니다.
 * 모든 그리기 함수는 자기가 바꾼 상태(대시, 투명도)를 원래대로 돌려놓습니다.
 */
export class Painter {
  constructor(readonly ctx: CanvasRenderingContext2D, readonly palette: ThemePalette) {}

  color(paint: Paint): string {
    return this.palette.color(paint);
  }

  alpha(paint: Paint, a: number): string {
    return this.palette.alpha(paint, a);
  }

  fillRect(x: number, y: number, w: number, h: number, fill: Paint): void {
    this.ctx.fillStyle = this.color(fill);
    this.ctx.fillRect(x, y, w, h);
  }

  strokeRect(x: number, y: number, w: number, h: number, style: StrokeStyle): void {
    this.applyStroke(style);
    this.ctx.strokeRect(x, y, w, h);
    this.resetStroke();
  }

  /** 점들을 이은 선. close 면 닫힌 도형 */
  path(points: readonly Vec2[], style: StrokeStyle, close = false): void {
    if (points.length < 2) return;
    this.applyStroke(style);
    this.trace(points, close);
    this.ctx.stroke();
    this.resetStroke();
  }

  /** 서로 떨어진 여러 선분을 한 번에 그립니다. */
  segments(lines: ReadonlyArray<readonly [Vec2, Vec2]>, style: StrokeStyle): void {
    this.applyStroke(style);
    this.ctx.beginPath();
    lines.forEach(([a, b]) => {
      this.ctx.moveTo(a[0], a[1]);
      this.ctx.lineTo(b[0], b[1]);
    });
    this.ctx.stroke();
    this.resetStroke();
  }

  polygon(points: readonly Vec2[], fill: Paint, stroke?: StrokeStyle): void {
    this.trace(points, true);
    this.ctx.fillStyle = this.color(fill);
    this.ctx.fill();
    if (stroke) {
      this.applyStroke(stroke);
      this.ctx.stroke();
      this.resetStroke();
    }
  }

  circle(x: number, y: number, r: number, fill: Paint): void {
    this.ctx.fillStyle = this.color(fill);
    this.ctx.beginPath();
    this.ctx.arc(x, y, r, 0, Math.PI * 2);
    this.ctx.fill();
  }

  arc(x: number, y: number, r: number, from: number, to: number, counterClockwise: boolean, style: StrokeStyle): void {
    this.applyStroke(style);
    this.ctx.beginPath();
    this.ctx.arc(x, y, r, from, to, counterClockwise);
    this.ctx.stroke();
    this.resetStroke();
  }

  ellipse(x: number, y: number, rx: number, ry: number, fill: Paint): void {
    this.ctx.fillStyle = this.color(fill);
    this.ctx.beginPath();
    this.ctx.ellipse(x, y, rx, ry, 0, 0, Math.PI * 2);
    this.ctx.fill();
  }

  text(value: string, x: number, y: number, style: TextStyle = {}): void {
    const c = this.ctx;
    c.fillStyle = this.color(style.color ?? 'ink-3');
    c.font = this.palette.font(style.weight ?? 500, style.size ?? 10, style.family ?? 'mono');
    c.textAlign = style.align ?? 'left';
    c.textBaseline = style.baseline ?? 'alphabetic';
    c.fillText(value, x, y);
  }

  /** (x, y) 로 옮기고 rot 만큼 돌린 좌표계에서 draw 를 실행합니다. */
  within(x: number, y: number, rot: number, draw: () => void): void {
    this.ctx.save();
    this.ctx.translate(x, y);
    this.ctx.rotate(rot);
    draw();
    this.ctx.restore();
  }

  /** 테이프로 봉한 택배 상자 측면 */
  box(x: number, yTop: number, w: number, h: number): void {
    this.fillRect(x, yTop, w, h, 'kraft');
    this.strokeRect(x + 0.5, yTop + 0.5, w - 1, h - 1, { color: 'kraft-2', width: 1 });
    this.path([[x + w / 2, yTop], [x + w / 2, yTop + h * 0.45]], { color: 'kraft-2', width: 1 });
  }

  /** 위에서 내려다본 사람(어깨 타원 + 머리) */
  person(x: number, y: number, scale: number, color: Paint, rot: number): void {
    this.within(x, y, rot, () => {
      this.ellipse(0, 0, 0.08 * scale, 0.17 * scale, color);
      this.circle(0, 0, 0.065 * scale, 'sheet');
      this.circle(0, 0, 0.05 * scale, color);
    });
  }

  /** 바닥에 붙인 ArUco 마커(무늬는 seed 로 결정) */
  aruco(x: number, y: number, size: number, seed: number): void {
    const half = size / 2, unit = size / 6;
    this.fillRect(x - half, y - half, size, size, 'ink');
    for (let i = 0; i < 4; i++) {
      for (let j = 0; j < 4; j++) {
        if ((seed * 7 + i * 3 + j * 5 + i * j) % 3 === 0) {
          this.fillRect(x - half + unit * (1 + i), y - half + unit * (1 + j), unit, unit, 'sheet');
        }
      }
    }
  }

  private trace(points: readonly Vec2[], close: boolean): void {
    const c = this.ctx;
    c.beginPath();
    points.forEach((p, i) => (i ? c.lineTo(p[0], p[1]) : c.moveTo(p[0], p[1])));
    if (close) c.closePath();
  }

  private applyStroke(style: StrokeStyle): void {
    const c = this.ctx;
    c.strokeStyle = this.color(style.color);
    c.lineWidth = style.width ?? 1;
    c.lineCap = style.cap ?? 'butt';
    c.lineJoin = style.join ?? 'miter';
    c.globalAlpha = style.alpha ?? 1;
    c.setLineDash(style.dash ? [...style.dash] : []);
  }

  private resetStroke(): void {
    this.ctx.setLineDash([]);
    this.ctx.globalAlpha = 1;
  }
}
