import { useVideoFrame, useVideoState } from './VideoContext';
import { useCameraGestures } from './useCameraGestures';
import './UnityView.css';

const EMPTY_TEXT: Readonly<Record<string, string>> = {
  disabled: 'Unity 연동이 꺼져 있습니다 (.env 의 VITE_UNITY_LINK_ENABLED)',
  connecting: 'rosbridge 에 접속하는 중입니다',
  offline: 'rosbridge 에 연결되지 않았습니다',
  waiting: 'Unity 카메라 영상을 기다리는 중입니다',
};

/** Unity 카메라가 보내는 영상. 영상이 없으면 이유를 글로 알려 줍니다. */
export function UnityView() {
  const frame = useVideoFrame();
  const state = useVideoState();
  const gestures = useCameraGestures();
  return (
    <div className={gestures.enabled ? 'unity-view draggable' : 'unity-view'} title={gestures.hint} {...gestures.props}>
      {frame ? <img src={frame.src} alt="Unity 시뮬레이션 화면" draggable={false} /> : <p className="k">{EMPTY_TEXT[state] ?? '영상 없음'}</p>}
    </div>
  );
}
