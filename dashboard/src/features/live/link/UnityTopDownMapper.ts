import type { RosPose } from './PoseParser';
import type { PlanMapper, RobotPlacement } from './RobotPlacement';

/**
 * Unity 가 ROS 좌표(FLU)로 보낸 위치를, Unity 씬을 위에서 본 평면도 좌표로 바꿉니다.
 * ROS x = Unity z(화면 위), ROS y = -Unity x(화면 왼쪽)입니다.
 * 평면도 좌표는 [Unity x, -Unity z] 이고, 방향은 캔버스 기준(0 = 오른쪽, 시계 방향이 +)입니다.
 */
export class UnityTopDownMapper implements PlanMapper {
  toPlan(pose: RosPose): RobotPlacement {
    return { at: [-pose.y, -pose.x], heading: -Math.PI / 2 - pose.yaw };
  }
}
