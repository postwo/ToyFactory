import { StatusBadge } from '../../../shared/ui';
import type { Tone } from '../../../shared/ui/tone';
import type { UnityLinkState } from '../link';
import { useUnityLinkState } from './LinkContext';

const BADGES: Readonly<Record<UnityLinkState, { readonly tone: Tone; readonly text: string }>> = {
  disabled: { tone: 'hold', text: '시뮬레이션' },
  connecting: { tone: 'wait', text: 'Unity 접속 중' },
  waiting: { tone: 'wait', text: 'Unity 값 대기' },
  live: { tone: 'go', text: 'Unity 연결됨' },
  stale: { tone: 'alert', text: 'Unity 값 끊김' },
  offline: { tone: 'fault', text: 'Unity 연결 안 됨' },
};

/** 평면도의 LIMO 가 Unity 값인지 시뮬레이션인지 알려 주는 표시 */
export function LinkBadge() {
  const badge = BADGES[useUnityLinkState()];
  return <StatusBadge tone={badge.tone} small>{badge.text}</StatusBadge>;
}
