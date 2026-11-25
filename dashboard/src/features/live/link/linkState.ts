import type { ConnectionState } from '../../../shared/rosbridge';

/** disabled 꺼짐 · connecting 접속 중 · waiting 접속했지만 값 없음 · live 수신 중 · stale 값이 끊김 · offline 접속 실패 */
export type UnityLinkState = 'disabled' | 'connecting' | 'waiting' | 'live' | 'stale' | 'offline';

export interface LinkStateInput {
  readonly enabled: boolean;
  readonly connection: ConnectionState;
  /** 마지막 수신 후 경과 시간(ms). 받은 적이 없으면 null */
  readonly ageMs: number | null;
  readonly staleMs: number;
}

/** 위치 연동과 영상 수신이 같은 기준으로 상태를 말하도록 한 곳에서 정합니다. */
export function resolveLinkState({ enabled, connection, ageMs, staleMs }: LinkStateInput): UnityLinkState {
  if (!enabled) return 'disabled';
  if (connection === 'closed') return 'offline';
  if (connection !== 'open') return 'connecting';
  if (ageMs == null) return 'waiting';
  return ageMs > staleMs ? 'stale' : 'live';
}
