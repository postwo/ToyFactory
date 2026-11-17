import { CanvasRenderer } from '../../../shared/canvas/CanvasRenderer';
import type { Painter } from '../../../shared/canvas/Painter';
import { Viewport } from '../../../shared/canvas/Viewport';
import type { Vec2 } from '../../../shared/lib/math';
import type { ThemePalette } from '../../../shared/theme/ThemePalette';
import { RobotArm } from '../domain/RobotArm';
import type { ArmScene } from '../presentation/types';

const FLOOR_Y = -0.28;
const BOX_W = 0.15;
const BOX_H = 0.09;

/** 로봇팔 측면도: 선반에서 상자를 집어 LIMO 적재함에 내려놓는 동작 */
export class ArmRenderer extends CanvasRenderer<ArmScene> {
  constructor(palette: ThemePalette) {
    super(palette, 0.68);
  }

  protected draw(p: Painter, width: number, height: number, scene: ArmScene): void {
    const v = new Viewport(width / 1.55, width * 0.43, height * 0.8, true);
    this.drawGround(p, v, width);
    this.drawShelf(p, v, scene);
    if (scene.docked) this.drawDockedLimo(p, v, scene);
    else this.drawLimoAway(p, v);
    this.drawArm(p, v, scene);
    if (scene.lowerGuide) this.drawLowerGuide(p, v, scene);
    if (scene.pose.failed) p.text('NO_OBJECT', v.x(RobotArm.SHELF_X), v.y(0.66), { color: 'fault', weight: 600, size: 11, align: 'center' });
  }

  private box(p: Painter, v: Viewport, left: number, top: number): void {
    p.box(v.x(left), v.y(top), v.len(BOX_W), v.len(BOX_H));
  }

  private drawGround(p: Painter, v: Viewport, width: number): void {
    const fy = v.y(FLOOR_Y);
    p.path([[0, fy + 0.5], [width, fy + 0.5]], { color: 'rule-2' });
    const hatches: Array<[Vec2, Vec2]> = [];
    for (let x = 0; x < width; x += 8) hatches.push([[x, fy + 1], [x - 5, fy + 6]]);
    p.segments(hatches, { color: 'rule' });
    [0, 0.2, 0.4, 0.6].forEach((h) => {
      p.fillRect(4, v.y(h), 5, 1, 'ink-3');
      p.text(h.toFixed(1), 12, v.y(h) + 3, { size: 9 });
    });
    p.fillRect(v.x(-0.62), v.y(0), v.len(0.84), v.len(0.28), 'sheet');
    p.strokeRect(v.x(-0.62) + 0.5, v.y(0) + 0.5, v.len(0.84), v.len(0.28), { color: 'rule-2' });
  }

  private drawShelf(p: Painter, v: Viewport, scene: ArmScene): void {
    const sx = RobotArm.SHELF_X, post = { color: 'ink-2', width: 2 } as const;
    p.segments([
      [[v.x(sx - 0.12), v.y(0)], [v.x(sx - 0.12), v.y(0.6)]],
      [[v.x(sx + 0.11), v.y(0)], [v.x(sx + 0.11), v.y(0.6)]],
    ], post);
    RobotArm.LEVELS.forEach((level, i) => {
      p.path([[v.x(sx - 0.12), v.y(level)], [v.x(sx + 0.11), v.y(level)]], post);
      p.text(`${i + 1}단`, v.x(sx - 0.15), v.y(level) - 3, { size: 9, align: 'right' });
      const held = scene.pose.holding && i === scene.slot;
      if (scene.shelf[i] && !held) this.box(p, v, sx - BOX_W / 2, level + BOX_H);
    });
  }

  private drawDockedLimo(p: Painter, v: Viewport, scene: ArmScene): void {
    p.fillRect(v.x(0.36), v.y(0), v.len(0.42), v.len(0.24), 'ink');
    p.fillRect(v.x(0.42), v.y(0) - v.len(0.035), v.len(0.30), v.len(0.035), 'sunk');
    p.fillRect(v.x(0.41), v.y(0) - v.len(0.05), v.len(0.02), v.len(0.05), 'ink');
    p.fillRect(v.x(0.71), v.y(0) - v.len(0.05), v.len(0.02), v.len(0.05), 'ink');
    [0.45, 0.69].forEach((wx) => {
      p.circle(v.x(wx), v.y(-0.215), v.len(0.065), 'ink-2');
      p.circle(v.x(wx), v.y(-0.215), v.len(0.025), 'sunk');
    });
    if (scene.cargo && !scene.pose.holding) this.box(p, v, RobotArm.TRAY_X - BOX_W / 2, RobotArm.TRAY_TOP);
    p.text('LIMO 적재함', v.x(0.57), v.y(-0.08) + 4, { align: 'center' });
  }

  private drawLimoAway(p: Painter, v: Viewport): void {
    p.strokeRect(v.x(0.36) + 0.5, v.y(0) + 0.5, v.len(0.42), v.len(0.24), { color: 'rule-2', dash: [4, 4] });
    p.text('LIMO 주행 중', v.x(0.57), v.y(-0.1), { align: 'center' });
  }

  private drawArm(p: Painter, v: Viewport, scene: ArmScene): void {
    const { pose, joints } = scene, S = RobotArm.SHOULDER;
    p.fillRect(v.x(-0.07), v.y(S[1] - 0.02), v.len(0.14), v.len(S[1] - 0.02), 'ink');
    const link = (a: Vec2, b: Vec2, w: number) => {
      const line = [v.point(a), v.point(b)];
      p.path(line, { color: 'ink', width: w + 3, cap: 'round' });
      p.path(line, { color: 'safety', width: w, cap: 'round' });
    };
    link(S, joints.elbow, v.len(0.06));
    link(joints.elbow, joints.wrist, v.len(0.05));
    // 손목 → 그리퍼
    const wx = joints.wrist[0], top = pose.side[1] + 0.035, bottom = pose.side[1] - 0.04, open = 0.035 + pose.grip * 0.05;
    p.path([v.point(joints.wrist), [v.x(wx), v.y(top)]], { color: 'ink', width: v.len(0.03), cap: 'round' });
    p.segments([
      [[v.x(wx - open), v.y(top)], [v.x(wx + open), v.y(top)]],
      [[v.x(wx - open), v.y(top)], [v.x(wx - open), v.y(bottom)]],
      [[v.x(wx + open), v.y(top)], [v.x(wx + open), v.y(bottom)]],
    ], { color: 'ink', width: v.len(0.018) });
    if (pose.holding) this.box(p, v, pose.side[0] - BOX_W / 2, pose.side[1]);
    [S, joints.elbow, joints.wrist].forEach((j) => {
      const [x, y] = v.point(j);
      p.circle(x, y, v.len(0.03), 'ink');
      p.circle(x, y, v.len(0.012), 'sheet');
    });
  }

  private drawLowerGuide(p: Painter, v: Viewport, scene: ArmScene): void {
    const gx = RobotArm.TRAY_X + 0.13, z = scene.pose.side[1], top = RobotArm.TRAY_TOP;
    p.path([[v.x(gx), v.y(0.36)], [v.x(gx), v.y(top)]], { color: 'ink-3', dash: [2, 3] });
    p.text(`↓ ${Math.max(0, (z - top) * 100).toFixed(0)} cm`, v.x(RobotArm.TRAY_X + 0.15), v.y((z + top) / 2), { size: 9 });
  }
}
