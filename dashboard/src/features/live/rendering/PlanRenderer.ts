import { CanvasRenderer } from '../../../shared/canvas/CanvasRenderer';
import type { Painter } from '../../../shared/canvas/Painter';
import { Viewport } from '../../../shared/canvas/Viewport';
import type { Vec2 } from '../../../shared/lib/math';
import type { ThemePalette } from '../../../shared/theme/ThemePalette';
import {
  ARM_BASE, MANUAL_AREA, PALLET, PERSON_TRACK_S, SHELF, SIGN_TRACK_S, STATION_UNLOAD, STATION_WAREHOUSE, TRACK, WORLD,
} from '../domain/world';
import type { PlanScene } from '../presentation/types';

const PAD_LEFT = 26;
const PAD_TOP = 18;
const PAD_RIGHT = 8;
const CHEVRONS = [0.12, 0.38, 0.62, 0.88];

/** /sim/ground_truth 평면도: 바닥 격자, 라인, 작업대·선반·로봇팔, LIMO, 사람·표지판 */
export class PlanRenderer extends CanvasRenderer<PlanScene> {
  constructor(palette: ThemePalette) {
    super(palette, WORLD.height / WORLD.width);
  }

  protected draw(p: Painter, width: number, _height: number, scene: PlanScene): void {
    const v = new Viewport((width - PAD_LEFT - PAD_RIGHT) / WORLD.width, PAD_LEFT, PAD_TOP);
    this.drawFloor(p, v);
    this.drawTrack(p, v, scene);
    this.drawWorkcell(p, v, scene);
    if (scene.manualArea) this.drawManualArea(p, v);
    if (scene.cone) this.drawCone(p, v, scene);
    this.drawRobot(p, v, scene);
    this.drawHeldBox(p, v, scene);
    this.drawStations(p, v);
    this.drawPallet(p, v, scene);
    if (scene.person) this.drawPerson(p, v, scene.person);
    if (scene.stopSign) this.drawStopSign(p, v);
    this.drawScaleBar(p, v);
  }

  private drawFloor(p: Painter, v: Viewport): void {
    p.fillRect(v.x(0), v.y(0), v.len(WORLD.width), v.len(WORLD.height), 'sunk');
    const gridLine = (major: boolean) => ({ color: major ? 'rule-2' : 'rule', width: 1, alpha: major ? 0.55 : 0.7 });
    for (let gx = 0; gx <= WORLD.width + 1e-6; gx += 0.5) {
      p.path([[v.x(gx) + 0.5, v.y(0)], [v.x(gx) + 0.5, v.y(WORLD.height)]], gridLine(gx % 1 === 0));
    }
    for (let gy = 0; gy <= WORLD.height + 1e-6; gy += 0.5) {
      p.path([[v.x(0), v.y(gy) + 0.5], [v.x(WORLD.width), v.y(gy) + 0.5]], gridLine(gy % 1 === 0));
    }
    for (let lx = 0; lx <= WORLD.width; lx += 1) p.text(String(lx), v.x(lx), 12, { align: 'center' });
    for (let ly = 0; ly <= WORLD.height; ly += 1) p.text(String(ly), PAD_LEFT - 6, v.y(ly), { align: 'right', baseline: 'middle' });
    p.text('m', v.x(WORLD.width) - 10, 12);
  }

  private drawTrack(p: Painter, v: Viewport, scene: PlanScene): void {
    const round = { cap: 'round', join: 'round' } as const;
    p.path(TRACK.sample(0, 1, 360).map((pt) => v.point(pt)), { color: 'tape', width: Math.max(4, v.len(0.05)), ...round }, true);
    const trail = scene.trail;
    if (trail) {
      p.path(trail.points.map((pt) => v.point(pt)), {
        color: p.alpha(trail.tone, trail.opacity), width: Math.max(trail.minWidth, v.len(trail.width)), ...round,
      });
    }
    CHEVRONS.forEach((s) => {
      const [x, y] = v.point(TRACK.pointAt(s));
      p.within(x, y, TRACK.headingAt(s, 0.005), () => p.path([[-3, -4], [2, 0], [-3, 4]], { color: 'sunk', width: 2, ...round }));
    });
  }

  private drawWorkcell(p: Painter, v: Viewport, scene: PlanScene): void {
    const cy = WORLD.cy;
    // 작업대
    p.fillRect(v.x(0.08), v.y(cy - 0.55), v.len(0.78), v.len(1.1), 'sheet');
    p.strokeRect(v.x(0.08) + 0.5, v.y(cy - 0.55) + 0.5, v.len(0.78), v.len(1.1), { color: 'rule-2' });
    p.text('작업대', v.x(0.12), v.y(cy - 0.42));
    // 선반 3단(평면도에서는 겹쳐 보이는 칸)
    p.strokeRect(v.x(SHELF[0] - 0.13), v.y(SHELF[1] - 0.2), v.len(0.26), v.len(0.4), { color: 'ink-2', width: 1.5 });
    scene.shelf.forEach((filled, level) => {
      const bx = v.x(SHELF[0] - 0.09 + level * 0.012), by = v.y(SHELF[1] - 0.16 + level * 0.11), bs = v.len(0.11);
      if (filled) {
        p.fillRect(bx, by, bs * 1.6, bs * 0.8, 'kraft');
        p.strokeRect(bx + 0.5, by + 0.5, bs * 1.6, bs * 0.8, { color: 'kraft-2' });
      } else {
        p.strokeRect(bx + 0.5, by + 0.5, bs * 1.6, bs * 0.8, { color: 'rule-2', dash: [3, 2] });
      }
      p.text(`${level + 1}단`, v.x(SHELF[0] + 0.14), by + bs * 0.6, { size: 9 });
    });
    p.text('선반', v.x(SHELF[0]), v.y(SHELF[1] + 0.33), { align: 'center' });
    this.drawArmProjection(p, v, scene.arm.plan);
  }

  private drawArmProjection(p: Painter, v: Viewport, grip: Vec2): void {
    const angle = Math.atan2(grip[1] - ARM_BASE[1], grip[0] - ARM_BASE[0]);
    const reach = Math.hypot(grip[0] - ARM_BASE[0], grip[1] - ARM_BASE[1]);
    const elbow: Vec2 = [ARM_BASE[0] + Math.cos(angle + 0.5) * reach * 0.52, ARM_BASE[1] + Math.sin(angle + 0.5) * reach * 0.52];
    const links = [v.point(ARM_BASE), v.point(elbow), v.point(grip)];
    const round = { cap: 'round', join: 'round' } as const;
    p.path(links, { color: 'ink', width: Math.max(9, v.len(0.075)) + 2, ...round });
    p.path(links, { color: 'safety', width: Math.max(7, v.len(0.06)), ...round });
    const [bx, by] = links[0];
    p.circle(bx, by, v.len(0.075), 'ink');
    p.circle(bx, by, v.len(0.04), 'safety');
    p.circle(links[1][0], links[1][1], v.len(0.03), 'ink');
  }

  private drawManualArea(p: Painter, v: Viewport): void {
    const a = MANUAL_AREA;
    p.strokeRect(v.x(a.x0), v.y(a.y0), v.len(a.x1 - a.x0), v.len(a.y1 - a.y0), { color: 'manual', dash: [6, 4], width: 1.5 });
  }

  /** 진행 방향 앞 1.0 m 경로 영역 */
  private drawCone(p: Painter, v: Viewport, scene: PlanScene): void {
    const color = scene.cone?.alert ? 'alert' : 'ink-3', k = v.scale;
    const [x, y] = v.point(scene.robot.at);
    p.within(x, y, scene.robot.heading, () =>
      p.polygon([[0.18 * k, -0.14 * k], [1.0 * k, -0.28 * k], [1.0 * k, 0.28 * k], [0.18 * k, 0.14 * k]], p.alpha(color, 0.1), { color, dash: [4, 4] }),
    );
  }

  private drawRobot(p: Painter, v: Viewport, scene: PlanScene): void {
    const { at, heading, tone, cargo } = scene.robot, k = v.scale;
    const [x, y] = v.point(at);
    p.arc(x, y, 0.27 * k, 0, Math.PI * 2, false, { color: tone, width: 2, alpha: 0.9 });
    p.within(x, y, heading, () => {
      const lw = 0.32 * k, lh = 0.24 * k;
      ([[-0.11, -0.135], [0.07, -0.135], [-0.11, 0.095], [0.07, 0.095]] as const).forEach(([wx, wy]) =>
        p.fillRect(wx * k, wy * k, 0.08 * k, 0.04 * k, 'ink'));
      p.fillRect(-lw / 2, -lh / 2, lw, lh, 'ink');
      p.fillRect(-lw / 2 + 0.03 * k, -lh / 2 + 0.03 * k, lw - 0.08 * k, lh - 0.06 * k, 'sunk');
      if (cargo) {
        p.fillRect(-0.09 * k, -0.07 * k, 0.16 * k, 0.14 * k, 'kraft');
        p.strokeRect(-0.09 * k, -0.07 * k, 0.16 * k, 0.14 * k, { color: 'kraft-2' });
        p.path([[-0.01 * k, -0.07 * k], [-0.01 * k, 0.07 * k]], { color: 'kraft-2' });
      }
      p.polygon([[lw / 2 - 0.01 * k, -0.05 * k], [lw / 2 + 0.05 * k, 0], [lw / 2 - 0.01 * k, 0.05 * k]], tone);
    });
  }

  /** 집고 있는 상자: 높이에 따라 크게, 그림자는 옆으로 */
  private drawHeldBox(p: Painter, v: Viewport, scene: PlanScene): void {
    const pose = scene.arm;
    const [gx, gy] = v.point(pose.plan);
    if (pose.holding) {
      const z = pose.side[1], size = v.len(0.15) * (1 + z * 0.9);
      p.fillRect(gx - size / 2 + z * 22, gy - size / 2 + z * 22, size, size, p.alpha('ink', 0.18));
      p.fillRect(gx - size / 2, gy - size / 2, size, size, 'kraft');
      p.strokeRect(gx - size / 2 + 0.5, gy - size / 2 + 0.5, size, size, { color: 'kraft-2' });
    }
    p.circle(gx, gy, v.len(0.035), 'ink');
  }

  private drawStations(p: Painter, v: Viewport): void {
    const W = STATION_WAREHOUSE, U = STATION_UNLOAD, mid = 'middle' as const;
    p.aruco(v.x(W[0] + 0.3), v.y(W[1]), v.len(0.16), 1);
    p.aruco(v.x(U[0] - 0.3), v.y(U[1]), v.len(0.16), 2);
    const title = { color: 'ink', weight: 600, size: 13, family: 'sans', baseline: mid } as const;
    p.text('1 창고', v.x(W[0] + 0.45), v.y(W[1] - 0.06), title);
    p.text('ArUco ID 1', v.x(W[0] + 0.45), v.y(W[1] + 0.1), { baseline: mid });
    p.text('2 하역 장소', v.x(U[0] - 0.45), v.y(U[1] - 0.06), { ...title, align: 'right' });
    p.text('ArUco ID 2', v.x(U[0] - 0.45), v.y(U[1] + 0.1), { align: 'right', baseline: mid });
    const center = { align: 'center', baseline: mid } as const;
    const P = TRACK.pointAt(PERSON_TRACK_S), S = TRACK.pointAt(SIGN_TRACK_S);
    p.text('수동 주행 공간', v.x(WORLD.cx), v.y(WORLD.cy), center);
    p.text('P · O', v.x(P[0]), v.y(P[1] + 0.2), center);
    p.text('S · G', v.x(S[0]), v.y(S[1] - 0.2), center);
  }

  private drawPallet(p: Painter, v: Viewport, scene: PlanScene): void {
    p.strokeRect(v.x(PALLET[0] - 0.16), v.y(PALLET[1] - 0.22), v.len(0.32), v.len(0.44), { color: 'rule-2', dash: [3, 3] });
    for (let i = 0; i < Math.min(3, scene.pallet); i++) {
      p.fillRect(v.x(PALLET[0] - 0.1), v.y(PALLET[1] - 0.18 + i * 0.13), v.len(0.2), v.len(0.1), 'kraft');
    }
    p.text('하역 구역', v.x(PALLET[0]), v.y(PALLET[1] + 0.34), { align: 'center' });
    if (scene.worker) p.person(v.x(scene.worker[0]), v.y(scene.worker[1]), v.scale, 'ink-2', 0);
  }

  private drawPerson(p: Painter, v: Viewport, person: NonNullable<PlanScene['person']>): void {
    const [x, y] = v.point(person.at), k = v.scale;
    p.person(x, y, k, 'alert', person.heading);
    p.strokeRect(x - 0.2 * k, y - 0.2 * k, 0.4 * k, 0.4 * k, { color: 'alert', dash: [4, 3], width: 1.5 });
    p.text(`사람 ${person.distance.toFixed(2)} m`, x + 0.24 * k, y - 0.08 * k, { color: 'alert', weight: 600, size: 11 });
  }

  private drawStopSign(p: Painter, v: Viewport): void {
    const S = TRACK.pointAt(SIGN_TRACK_S);
    const x = v.x(S[0] + 0.2), y = v.y(S[1] + 0.32), r = v.len(0.11);
    const octagon = Array.from({ length: 8 }, (_, i): Vec2 => {
      const a = Math.PI / 8 + (i * Math.PI) / 4;
      return [x + r * Math.cos(a), y + r * Math.sin(a)];
    });
    p.polygon(octagon, 'fault');
    p.text('STOP', x, y + 0.5, { color: '#ffffff', weight: 700, size: Math.max(7, r * 0.55), family: 'sans', align: 'center', baseline: 'middle' });
  }

  private drawScaleBar(p: Painter, v: Viewport): void {
    const { width: w, height: h } = WORLD;
    p.fillRect(v.x(w - 1.15), v.y(h - 0.14), v.scale, 2, 'ink');
    p.fillRect(v.x(w - 1.15), v.y(h - 0.19), 1.5, v.len(0.1), 'ink');
    p.fillRect(v.x(w - 0.15) - 1.5, v.y(h - 0.19), 1.5, v.len(0.1), 'ink');
    p.text('1 m', v.x(w - 0.65), v.y(h - 0.2), { color: 'ink', align: 'center' });
  }
}
