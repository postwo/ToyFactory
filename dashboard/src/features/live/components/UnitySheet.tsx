import { Panel } from '../../../shared/ui';
import { LinkStateBadge } from './LinkStateBadge';
import { UnityView } from './UnityView';
import { useCameraControl } from './CameraContext';
import { useVideoState } from './VideoContext';

/** 1행 왼쪽: Unity 디지털트윈 영상. 시점 조절 버튼과 조작 안내는 영상 위에 겹칩니다. */
export function UnitySheet({ note }: { readonly note?: string }) {
  const state = useVideoState();
  const camera = useCameraControl();
  return (
    <Panel
      title="Unity 디지털트윈" className="twin" padded={false}
      aside={<>{note && <b className="unity-note">{note}</b>}<LinkStateBadge state={state} /></>}
    >
      <div className="viewport">
        <UnityView />
        {camera.enabled && (
          <>
            <div className="vp-tools"><button type="button" className="btn sm" onClick={() => camera.reset()}>⟲ 초기 시점</button></div>
            <span className="vp-hint">드래그 회전 · Shift+드래그 이동 · 휠 줌</span>
          </>
        )}
      </div>
    </Panel>
  );
}
