import { CanvasRenderer } from '../../../shared/canvas/CanvasRenderer';
import type { Painter } from '../../../shared/canvas/Painter';
import { Viewport } from '../../../shared/canvas/Viewport';
import type { Vec2 } from '../../../shared/lib/math';
import type { ThemePalette } from '../../../shared/theme/ThemePalette';
import type { Area, WorkcellLayout } from '../domain/workcellLayout';
import type { RobotPlacement } from '../link';

export interface WorkcellScene {
  /** Unity 에서 받은 LIMO 위치. 받은 값이 없으면 null */
  readonly robot: RobotPlacement | null;
}

const GRID_STEP = 0.5;

/** Unity 작업 셀을 위에서 본 평면도: 작업대, 라인, 포장·키팅 위치, FR5, LIMO */
export class WorkcellRenderer extends CanvasRenderer<WorkcellScene> {
  constructor(palette: ThemePalette, private readonly layout: WorkcellLayout) {
    super(palette, (layout.bounds.maxZ - layout.bounds.minZ) / (layout.bounds.maxX - layout.bounds.minX));
  }

  protected draw(p: Painter, width: number, height: number, scene: WorkcellScene): void {
    const { bounds } = this.layout;
    const scale = width / (bounds.maxX - bounds.minX);
    const v = new Viewport(scale, -bounds.minX * scale, bounds.maxZ * scale, true);
    this.drawFloor(p, v, width, height);
    this.layout.tables.forEach((table) => this.drawArea(p, v, table, 'sheet', 'rule-2'));
    this.drawArea(p, v, this.layout.robotStand, 'rule', 'ink-3');
    this.layout.lines.forEach((line) => p.fillRect(...this.rect(v, line), 'safety'));
    this.drawPlaces(p, v);
    this.drawArm(p, v);
    this.drawLimo(p, v, scene.robot);
    this.drawScaleBar(p, v);
  }

  private rect(v: Viewport, a: Area): [number, number, number, number] {
    return [v.x(a.x - a.width / 2), v.y(a.z + a.depth / 2), v.len(a.width), Math.max(2, v.len(a.depth))];
  }

  private drawArea(p: Painter, v: Viewport, a: Area, fill: string, stroke: string): void {
    const [x, y, w, h] = this.rect(v, a);
    p.fillRect(x, y, w, h, fill);
    p.strokeRect(x + 0.5, y + 0.5, w, h, { color: stroke });
  }

  private drawFloor(p: Painter, v: Viewport, width: number, height: number): void {
    p.fillRect(0, 0, width, height, 'sunk');
    const { bounds } = this.layout;
    const grid = { color: 'rule', alpha: 0.7 };
    for (let x = Math.ceil(bounds.minX / GRID_STEP) * GRID_STEP; x <= bounds.maxX; x += GRID_STEP) {
      p.path([[v.x(x) + 0.5, 0], [v.x(x) + 0.5, height]], grid);
    }
    for (let z = Math.ceil(bounds.minZ / GRID_STEP) * GRID_STEP; z <= bounds.maxZ; z += GRID_STEP) {
      p.path([[0, v.y(z) + 0.5], [width, v.y(z) + 0.5]], grid);
    }
  }

  private drawPlaces(p: Painter, v: Viewport): void {
    this.layout.places.forEach((place) => {
      const [x, y, w, h] = this.rect(v, place);
      p.strokeRect(x, y, w, h, { color: 'ink-2', width: 2 });
      p.text(place.label, v.x(place.x), v.y(place.z), { color: 'ink', size: 11, family: 'sans', align: 'center', baseline: 'middle' });
    });
  }

  private drawArm(p: Painter, v: Viewport): void {
    const points = this.layout.armInitial.map((joint) => v.point(joint));
    const round = { cap: 'round', join: 'round' } as const;
    p.path(points, { color: 'ink', width: v.len(0.08) + 2, ...round });
    p.path(points, { color: 'rule-2', width: v.len(0.08), ...round });
    points.forEach(([x, y]) => p.circle(x, y, v.len(0.03), 'ink'));
    p.text('FR5', points[0][0] + v.len(0.07), points[0][1], { color: 'ink', weight: 600, size: 11, baseline: 'middle' });
  }

  /** 받은 값이 없으면 씬의 초기 위치를 점선 윤곽으로만 그려, 실제 위치가 아님을 구분합니다. */
  private drawLimo(p: Painter, v: Viewport, robot: RobotPlacement | null): void {
    const { limo } = this.layout;
    const { x: homeX, z: homeZ, unityYawDeg } = limo.initial;
    const x = robot ? v.x(robot.at[0]) : v.x(homeX);
    const y = robot ? v.y(-robot.at[1]) : v.y(homeZ);
    // Unity yaw 0 은 화면 위쪽이므로 캔버스 각도로는 -90 도부터 셉니다.
    const heading = robot ? robot.heading : ((unityYawDeg - 90) * Math.PI) / 180;
    const half: Vec2 = [v.len(limo.length) / 2, v.len(limo.width) / 2];
    p.within(x, y, heading, () => {
      const body: Vec2[] = [[-half[0], -half[1]], [half[0], -half[1]], [half[0], half[1]], [-half[0], half[1]]];
      if (robot) p.polygon(body, 'ink');
      else p.path(body, { color: 'ink-2', width: 1.5, dash: [4, 3] }, true);
      p.polygon([[half[0] - 2, -half[1] * 0.5], [half[0] + v.len(0.06), 0], [half[0] - 2, half[1] * 0.5]], robot ? 'go' : 'ink-3');
    });
    const label = robot ? 'LIMO' : 'LIMO (초기 위치)';
    p.text(label, x, y + half[1] + 14, { color: 'ink', size: 11, family: 'sans', align: 'center' });
  }

  private drawScaleBar(p: Painter, v: Viewport): void {
    const { bounds } = this.layout;
    const x = v.x(bounds.maxX - 0.6), y = v.y(bounds.maxZ - 0.06);
    p.fillRect(x, y, v.len(0.5), 2, 'ink');
    p.text('0.5 m', x + v.len(0.25), y - 5, { color: 'ink', align: 'center' });
  }
}
