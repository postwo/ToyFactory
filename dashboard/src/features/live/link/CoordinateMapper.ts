import type { UnityLinkConfig } from '../../../config/env';
import type { RosPose } from './PoseParser';
import type { RobotPlacement } from './RobotPlacement';

export type FrameConfig = Pick<UnityLinkConfig, 'originX' | 'originY' | 'yawOffsetDeg'>;

/**
 * ROS 좌표(y 왼쪽, 반시계가 +)를 평면도 좌표(y 아래쪽)로 바꿉니다.
 * y 축이 뒤집히므로 방향의 부호도 뒤집힙니다.
 */
export class CoordinateMapper {
  private readonly yawOffset: number;

  constructor(private readonly frame: FrameConfig) {
    this.yawOffset = (frame.yawOffsetDeg * Math.PI) / 180;
  }

  toPlan(pose: RosPose): RobotPlacement {
    return {
      at: [this.frame.originX + pose.x, this.frame.originY - pose.y],
      heading: -pose.yaw + this.yawOffset,
    };
  }
}
