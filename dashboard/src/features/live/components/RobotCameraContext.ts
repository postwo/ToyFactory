import { createServiceContext } from '../../../shared/hooks/createServiceContext';
import type { ViewModeControl } from '../camera';
import type { VideoFeed } from '../video';

/** 로봇에 달린 카메라 한 대 */
export interface RobotCamera {
  readonly id: string;
  readonly title: string;
  readonly feed: VideoFeed;
  /** 화면 모드를 고를 수 있는 카메라만. 재현 화면에는 없습니다. */
  readonly modes?: ViewModeControl;
}

export const [RobotCamerasProvider, useRobotCameras] = createServiceContext<readonly RobotCamera[]>('RobotCameras');
