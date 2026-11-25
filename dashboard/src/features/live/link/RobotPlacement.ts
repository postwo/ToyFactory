import type { Vec2 } from '../../../shared/lib/math';
import type { RosPose } from './PoseParser';

/** 평면도 좌표(m, y 아래쪽)에서의 LIMO 위치와 방향(rad) */
export interface RobotPlacement {
  readonly at: Vec2;
  readonly heading: number;
}

/** 평면도가 LIMO 위치를 어디서 받아 오는지 가리는 경계. 값이 없으면 null 이고 시뮬레이션 값을 씁니다. */
export interface RobotPoseSource {
  current(nowMs: number): RobotPlacement | null;
}

export const NO_POSE_SOURCE: RobotPoseSource = { current: () => null };

/** ROS 좌표를 평면도 좌표로 바꾸는 경계 */
export interface PlanMapper {
  toPlan(pose: RosPose): RobotPlacement;
}
