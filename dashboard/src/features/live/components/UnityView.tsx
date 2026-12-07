import { useVideoFrame, useVideoState } from './VideoContext';
import { useCameraGestures } from './useCameraGestures';
import { videoEmptyText } from './videoEmptyText';
import './UnityView.css';

/** Unity 카메라가 보내는 영상. 영상이 없으면 이유를 글로 알려 줍니다. */
export function UnityView() {
  const frame = useVideoFrame();
  const state = useVideoState();
  const gestures = useCameraGestures();
  return (
    <div className={gestures.enabled ? 'unity-view draggable' : 'unity-view'} title={gestures.hint} {...gestures.props}>
      {frame ? <img src={frame.src} alt="Unity 시뮬레이션 화면" draggable={false} /> : <p className="k">{videoEmptyText(state, 'VITE_UNITY_LINK_ENABLED')}</p>}
    </div>
  );
}
