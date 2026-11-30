import { useStore } from '../../../shared/hooks/useStore';
import { Sheet } from '../../../shared/ui';
import { LinkStateBadge } from './LinkStateBadge';
import type { RobotCamera } from './RobotCameraContext';
import { videoEmptyText } from './videoEmptyText';
import './RobotCameraSheet.css';

/** 로봇 카메라 영상 한 칸. 영상이 없으면 이유를 글로 알려 줍니다. */
export function RobotCameraSheet({ camera }: { readonly camera: RobotCamera }) {
  const frame = useStore(camera.feed.frame);
  const state = useStore(camera.feed.state);
  return (
    <Sheet title={camera.title} meta={camera.feed.topic} aside={<LinkStateBadge state={state} />} className="robot-camera">
      <div className="camera-view">
        {frame ? <img src={frame.src} alt={`${camera.title} 영상`} /> : <p className="k">{videoEmptyText(state, 'VITE_ROBOT_CAMERA_ENABLED')}</p>}
      </div>
    </Sheet>
  );
}
