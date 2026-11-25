import { createServiceContext } from '../../../shared/hooks/createServiceContext';
import type { VideoFeed } from '../video';

/** 로봇에 달린 카메라 한 대 */
export interface RobotCamera {
  readonly id: string;
  readonly title: string;
  readonly feed: VideoFeed;
}

export const [RobotCamerasProvider, useRobotCameras] = createServiceContext<readonly RobotCamera[]>('RobotCameras');
