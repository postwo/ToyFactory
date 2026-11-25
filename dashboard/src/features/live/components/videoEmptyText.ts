import type { UnityLinkState } from '../link';

const EMPTY_TEXT: Partial<Readonly<Record<UnityLinkState, string>>> = {
  disabled: 'Unity 연동이 꺼져 있습니다 (.env 의 VITE_UNITY_LINK_ENABLED)',
  connecting: 'rosbridge 에 접속하는 중입니다',
  offline: 'rosbridge 에 연결되지 않았습니다',
  waiting: 'Unity 카메라 영상을 기다리는 중입니다',
};

/** 아직 보여 줄 영상이 없을 때 그 이유 */
export function videoEmptyText(state: UnityLinkState): string {
  return EMPTY_TEXT[state] ?? '영상 없음';
}
