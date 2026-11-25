import { clamp, ease, lerp, lerpVec, type Vec2 } from '../../../shared/lib/math';
import { ARM_BASE, SHELF, STATION_WAREHOUSE } from './world';

export type ArmTarget = 'home' | 'aboveSlot' | 'slot' | 'aboveTray' | 'tray';
export type ArmProgram = 'load' | 'fail';

interface Keyframe {
  readonly at: number;
  readonly target: ArmTarget;
  readonly grip: number;
  readonly label: string;
}

export interface ArmPose {
  /** 측면도 좌표(m): 그리퍼 끝 */
  readonly side: Vec2;
  /** 평면도 좌표(m): 그리퍼 끝 */
  readonly plan: Vec2;
  /** 1 = 열림, 0 = 닫힘 */
  readonly grip: number;
  readonly label: string;
  readonly holding: boolean;
  readonly progress: number;
  readonly failed: boolean;
  readonly program: ArmProgram | null;
}

const frame = (at: number, target: ArmTarget, grip: number, label: string): Keyframe => ({ at, target, grip, label });

/** MoveIt 2 로 움직이는 로봇팔의 동작 순서: 키프레임 보간 */
export class RobotArm {
  static readonly LEVELS: readonly number[] = [0.42, 0.23, 0.04];
  static readonly SHELF_X = -0.40;
  static readonly TRAY_X = 0.56;
  static readonly TRAY_TOP = 0.11;

  /** 적재 동작 진행률 기준점 */
  static readonly GRASP_AT = 0.33;
  static readonly PLACE_AT = 0.80;
  static readonly RELEASE_AT = 0.82;
  static readonly FAIL_AT = 0.5;

  private static readonly PROGRAMS: Readonly<Record<ArmProgram, readonly Keyframe[]>> = {
    load: [
      frame(0, 'home', 1, '대기 자세'),
      frame(0.14, 'aboveSlot', 1, '선반 칸으로 이동'),
      frame(0.26, 'slot', 1, '상자 쪽으로 내려가기'),
      frame(0.33, 'slot', 0, '그리퍼 닫기 · 상자 집기'),
      frame(0.43, 'aboveSlot', 0, '들어올리기'),
      frame(0.60, 'aboveTray', 0, '적재함 위로 이동'),
      frame(0.76, 'tray', 0, '적재함에 천천히 내려놓기'),
      frame(0.82, 'tray', 1, '그리퍼 열기 · 놓기'),
      frame(0.90, 'aboveTray', 1, '위로 빠져나오기'),
      frame(1, 'home', 1, '대기 자세 복귀'),
    ],
    fail: [
      frame(0, 'home', 1, '대기 자세'),
      frame(0.2, 'aboveSlot', 1, '선반 칸으로 이동'),
      frame(0.38, 'slot', 1, '상자 쪽으로 내려가기'),
      frame(0.5, 'slot', 0, '그리퍼 닫기 · 상자 없음'),
      frame(0.7, 'aboveSlot', 1, '적재 실패 · NO_OBJECT'),
      frame(1, 'home', 1, '대기 자세 복귀'),
    ],
  };

  sideTarget(target: ArmTarget, slot = 0): Vec2 {
    const level = RobotArm.LEVELS[slot] ?? RobotArm.LEVELS[0];
    switch (target) {
      case 'home': return [0.10, 0.50];
      case 'aboveSlot': return [RobotArm.SHELF_X + 0.05, level + 0.24];
      case 'slot': return [RobotArm.SHELF_X, level + 0.09];
      case 'aboveTray': return [RobotArm.TRAY_X, 0.36];
      case 'tray': return [RobotArm.TRAY_X, RobotArm.TRAY_TOP];
    }
  }

  planTarget(target: ArmTarget): Vec2 {
    switch (target) {
      case 'home': return [ARM_BASE[0] + 0.16, ARM_BASE[1] - 0.10];
      case 'aboveSlot':
      case 'slot': return [SHELF[0] + 0.04, SHELF[1]];
      case 'aboveTray':
      case 'tray': return STATION_WAREHOUSE;
    }
  }

  rest(shelfEmpty: boolean): ArmPose {
    return {
      side: this.sideTarget('home'), plan: this.planTarget('home'), grip: 1,
      label: shelfEmpty ? '선반 비어 있음' : '대기 자세',
      holding: false, progress: 0, failed: false, program: null,
    };
  }

  pose(program: ArmProgram, progress: number, slot: number): ArmPose {
    const frames = RobotArm.PROGRAMS[program];
    let i = 0;
    while (i < frames.length - 2 && progress > frames[i + 1].at) i++;
    const a = frames[i], b = frames[i + 1];
    const u = ease(clamp((progress - a.at) / (b.at - a.at), 0, 1));
    return {
      side: lerpVec(this.sideTarget(a.target, slot), this.sideTarget(b.target, slot), u),
      plan: lerpVec(this.planTarget(a.target), this.planTarget(b.target), u),
      grip: lerp(a.grip, b.grip, u),
      label: b.label,
      holding: program === 'load' && progress >= RobotArm.GRASP_AT && progress < RobotArm.RELEASE_AT,
      progress,
      failed: program === 'fail' && progress >= RobotArm.FAIL_AT,
      program,
    };
  }

}
