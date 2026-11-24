import type { PlanScene } from '../presentation/types';
import type { RobotPlacement } from './RobotPlacement';

/** 평면도 장면의 LIMO 위치와 방향만 바꿉니다. 나머지(색, 짐 여부 등)는 그대로 둡니다. */
export function applyPlacement(scene: PlanScene, placement: RobotPlacement | null): PlanScene {
  if (!placement) return scene;
  return { ...scene, robot: { ...scene.robot, at: placement.at, heading: placement.heading } };
}
