import type { UnityLinkState } from '../link';

const EMPTY_TEXT: Partial<Readonly<Record<UnityLinkState, string>>> = {
  connecting: 'rosbridge 에 접속하는 중입니다',
  offline: 'rosbridge 에 연결되지 않았습니다',
  waiting: '카메라 영상을 기다리는 중입니다',
};

/** 아직 보여 줄 영상이 없을 때 그 이유. enableKey 는 이 영상을 켜는 환경변수 이름 */
export function videoEmptyText(state: UnityLinkState, enableKey: string): string {
  if (state === 'disabled') return `영상 연동이 꺼져 있습니다 (.env 의 ${enableKey})`;
  return EMPTY_TEXT[state] ?? '영상 없음';
}
