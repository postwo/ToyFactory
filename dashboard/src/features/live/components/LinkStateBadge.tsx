import { Pill, type PillKind } from '../../../shared/ui';
import type { UnityLinkState } from '../link';

const BADGES: Readonly<Record<UnityLinkState, { readonly kind: PillKind; readonly text: string }>> = {
  disabled: { kind: 'idle', text: '— 연동 꺼짐' },
  connecting: { kind: 'wait', text: '… 접속 중' },
  waiting: { kind: 'wait', text: '… 영상 대기' },
  live: { kind: 'ok', text: '● 수신 중' },
  stale: { kind: 'fail', text: '✕ 영상 끊김' },
  offline: { kind: 'fail', text: '✕ 연결 안 됨' },
};

/** 연결 상태를 글자와 색으로 보여 주는 표시. 화면의 모든 영상 칸이 함께 씁니다. */
export function LinkStateBadge({ state }: { readonly state: UnityLinkState }) {
  const badge = BADGES[state];
  return <span className="link-state"><Pill kind={badge.kind}>{badge.text}</Pill></span>;
}
