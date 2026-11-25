import { StatusBadge } from '../../../shared/ui';
import type { Tone } from '../../../shared/ui/tone';
import type { UnityLinkState } from '../link';

const BADGES: Readonly<Record<UnityLinkState, { readonly tone: Tone; readonly text: string }>> = {
  disabled: { tone: 'hold', text: '시뮬레이션' },
  connecting: { tone: 'wait', text: 'Unity 접속 중' },
  waiting: { tone: 'wait', text: 'Unity 값 대기' },
  live: { tone: 'go', text: 'Unity 연결됨' },
  stale: { tone: 'alert', text: 'Unity 값 끊김' },
  offline: { tone: 'fault', text: 'Unity 연결 안 됨' },
};

/** 연결 상태를 색과 글자로 보여 주는 표시. 위치 연동과 영상 수신이 함께 씁니다. */
export function LinkStateBadge({ state }: { readonly state: UnityLinkState }) {
  const badge = BADGES[state];
  return <StatusBadge tone={badge.tone} small>{badge.text}</StatusBadge>;
}
