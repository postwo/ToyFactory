import { Sheet } from '../../../shared/ui';
import { LinkStateBadge } from './LinkStateBadge';
import { UnityView } from './UnityView';
import { useVideoFeed, useVideoState } from './VideoContext';

/** 가운데 큰 칸: Unity 시뮬레이션 화면 */
export function UnitySheet() {
  const feed = useVideoFeed();
  const state = useVideoState();
  return (
    <Sheet title="Unity 화면" meta={feed.topic} aside={<LinkStateBadge state={state} />}>
      <UnityView />
    </Sheet>
  );
}
