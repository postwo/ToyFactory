import type { ThemePalette } from '../theme/ThemePalette';
import { Painter } from './Painter';

/**
 * 장면(Scene) 하나를 캔버스에 그리는 렌더러의 기반 클래스.
 * 고해상도 화면 맞춤과 지우기는 여기서 하고, 하위 클래스는 draw 만 구현합니다.
 */
export abstract class CanvasRenderer<TScene> {
  private static readonly MAX_DPR = 2;

  protected constructor(
    private readonly palette: ThemePalette,
    /** 높이 / 너비 */
    private readonly aspect: number,
  ) {}

  render(canvas: HTMLCanvasElement, scene: TScene): void {
    const width = canvas.clientWidth;
    if (!width) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;
    const height = Math.round(width * this.aspect);
    const dpr = Math.min(CanvasRenderer.MAX_DPR, window.devicePixelRatio || 1);
    const pxW = Math.round(width * dpr), pxH = Math.round(height * dpr);
    if (canvas.width !== pxW || canvas.height !== pxH) {
      canvas.width = pxW;
      canvas.height = pxH;
      canvas.style.height = `${height}px`;
    }
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, width, height);
    this.draw(new Painter(ctx, this.palette), width, height, scene);
  }

  protected abstract draw(painter: Painter, width: number, height: number, scene: TScene): void;
}
