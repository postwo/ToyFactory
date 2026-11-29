import { Sheet } from '../../../shared/ui';
import { LinkStateBadge } from './LinkStateBadge';
import { UnityView } from './UnityView';
import { useCameraControl } from './CameraContext';
import { useVideoFeed, useVideoState } from './VideoContext';

/** 가운데 큰 칸: Unity 시뮬레이션 화면 */
export function UnitySheet({ note }: { readonly note?: string }) {
  const feed = useVideoFeed();
  const state = useVideoState();
  const camera = useCameraControl();
  const tools = (
    <span className="unity-tools">
      {camera.enabled && (
        <button type="button" className="btn" onClick={() => camera.reset()}>
          초기 시점
        </button>
      )}
      {note && <b className="unity-note">{note}</b>}
      <LinkStateBadge state={state} />
    </span>
  );
  return (
    <Sheet title="Unity 디지털트윈" meta={feed.topic} aside={tools}>
      <UnityView />
    </Sheet>
  );
}
