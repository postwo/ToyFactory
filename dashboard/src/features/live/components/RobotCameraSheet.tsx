import { useStore } from '../../../shared/hooks/useStore';
import { Icon, Panel } from '../../../shared/ui';
import { LinkStateBadge } from './LinkStateBadge';
import type { RobotCamera } from './RobotCameraContext';
import { useZoom } from './useZoom';
import { videoEmptyText } from './videoEmptyText';
import { ViewModeButtons } from './ViewModeButtons';
import './RobotCameraSheet.css';

/** 로봇 카메라 영상 한 칸. 영상이 없으면 이유를 글로 알려 줍니다. 오른쪽 위 버튼으로 크게 볼 수 있습니다. */
export function RobotCameraSheet({ camera }: { readonly camera: RobotCamera }) {
  const frame = useStore(camera.feed.frame);
  const state = useStore(camera.feed.state);
  const zoom = useZoom();
  const label = `${camera.title} ${zoom.top === null ? '확대' : '확대 닫기'}`;
  return (
    // 크게 볼 때 칸이 화면 위로 떠도 격자의 자리는 남아 다른 카메라가 밀리지 않습니다.
    <div className="cam-slot">
      <Panel
        title={camera.title} className={zoom.top === null ? 'cam' : 'cam zoomed'} padded={false}
        aside={<>{camera.modes && <ViewModeButtons control={camera.modes} disabled={state !== 'live'} />}<LinkStateBadge state={state} /></>}
      >
        <div className="vid" onDoubleClick={zoom.toggle}>
          {frame ? <img src={frame.src} alt={`${camera.title} 영상`} /> : <p className="vid-empty">{videoEmptyText(state, 'VITE_ROBOT_CAMERA_ENABLED')}</p>}
          <button type="button" className="vid-zoom" aria-label={label} title={label} aria-pressed={zoom.top !== null} onClick={zoom.toggle}>
            <Icon name={zoom.top === null ? 'expand' : 'cross'} size={18} />
          </button>
        </div>
      </Panel>
      {/* 상단 바(시작·비상 정지)는 가리지 않도록 그 아래부터 덮습니다. */}
      {zoom.top !== null && <style>{`.cam.zoomed { top: ${zoom.top}px; }`}</style>}
    </div>
  );
}
