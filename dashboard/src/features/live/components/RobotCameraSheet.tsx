import { useStore } from '../../../shared/hooks/useStore';
import { Panel } from '../../../shared/ui';
import { LinkStateBadge } from './LinkStateBadge';
import type { RobotCamera } from './RobotCameraContext';
import { videoEmptyText } from './videoEmptyText';
import { ViewModeButtons } from './ViewModeButtons';
import './RobotCameraSheet.css';

/** 로봇 카메라 영상 한 칸. 영상이 없으면 이유를 글로 알려 줍니다. */
export function RobotCameraSheet({ camera }: { readonly camera: RobotCamera }) {
  const frame = useStore(camera.feed.frame);
  const state = useStore(camera.feed.state);
  return (
    <Panel
      title={camera.title} className="cam" padded={false}
      aside={<>{camera.modes && <ViewModeButtons control={camera.modes} disabled={state !== 'live'} />}<LinkStateBadge state={state} /></>}
    >
      <div className="vid">
        {frame ? <img src={frame.src} alt={`${camera.title} 영상`} /> : <p className="vid-empty">{videoEmptyText(state, 'VITE_ROBOT_CAMERA_ENABLED')}</p>}
      </div>
    </Panel>
  );
}
