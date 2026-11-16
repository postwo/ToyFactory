import { CanvasRenderer } from '../../../shared/canvas/CanvasRenderer';
import type { Painter } from '../../../shared/canvas/Painter';
import { clamp } from '../../../shared/lib/math';
import type { ThemePalette } from '../../../shared/theme/ThemePalette';
import { COMMANDS } from '../domain/manualControl';
import type { DialScene } from '../presentation/types';

const MAX_LINEAR = COMMANDS.FORWARD.linear;
const MAX_ANGULAR = COMMANDS.SPIN.angular;

/** 수동 조종 속도 방향 다이얼: 위쪽 화살표 = 선속도, 바깥 호 = 각속도 */
export class DialRenderer extends CanvasRenderer<DialScene> {
  constructor(palette: ThemePalette) {
    super(palette, 1);
  }

  protected draw(p: Painter, width: number, _height: number, scene: DialScene): void {
    const c = width / 2, R = width / 2 - 10;
    [1, 0.66, 0.33].forEach((f) => p.arc(c, c, R * f, 0, Math.PI * 2, false, { color: 'rule' }));
    p.segments([[[c - R, c], [c + R, c]], [[c, c - R], [c, c + R]]], { color: 'rule' });
    p.text(`${MAX_LINEAR.toFixed(2)} m/s`, c, c - R - 2, { size: 9, align: 'center' });

    const sweep = clamp(scene.angular / MAX_ANGULAR, -1, 1) * Math.PI * 0.75;
    if (Math.abs(sweep) > 0.02) p.arc(c, c, R * 0.9, -Math.PI / 2, -Math.PI / 2 - sweep, sweep > 0, { color: 'manual', width: 4 });

    const len = Math.min(1, scene.linear / MAX_LINEAR) * R;
    if (len > 2) {
      p.path([[c, c], [c, c - len]], { color: 'ink', width: 3 });
      p.polygon([[c - 6, c - len + 8], [c, c - len - 1], [c + 6, c - len + 8]], 'ink');
    }
    p.circle(c, c, 5, 'ink');
  }
}
