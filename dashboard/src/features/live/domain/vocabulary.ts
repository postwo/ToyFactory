import type { Tone } from '../../../shared/ui/tone';

/* 계획안 5장 · 부록 A 의 상태·음성·우선순위 용어 */

export type StateCode =
  | 'IDLE' | 'LOADING' | 'FOLLOWING' | 'UNLOAD_WAIT' | 'STOPPED' | 'STOPPED_BY_PERSON'
  | 'STOPPED_BY_OBSTACLE' | 'STOP_SIGN_WAIT' | 'LINE_LOST' | 'SAFE_STOP' | 'MANUAL';

export interface StateInfo {
  readonly label: string;
  readonly tone: Tone;
}

export const STATES: Readonly<Record<StateCode, StateInfo>> = {
  IDLE: { label: '대기', tone: 'wait' },
  LOADING: { label: '적재 중', tone: 'go' },
  FOLLOWING: { label: '라인 주행', tone: 'go' },
  UNLOAD_WAIT: { label: '하역 대기', tone: 'wait' },
  STOPPED: { label: '주먹 정지', tone: 'hold' },
  STOPPED_BY_PERSON: { label: '사람 감지 정지', tone: 'alert' },
  STOPPED_BY_OBSTACLE: { label: '물건 감지 정지', tone: 'alert' },
  STOP_SIGN_WAIT: { label: '표지판 일시 정지', tone: 'wait' },
  LINE_LOST: { label: '라인 분실', tone: 'fault' },
  SAFE_STOP: { label: '안전 정지', tone: 'fault' },
  MANUAL: { label: '수동 조종', tone: 'manual' },
};

export type VoiceCode = 'PERSON_STOP' | 'OBSTACLE_STOP' | 'RESUME' | 'LOAD_FAILED' | 'SAFE_STOP' | 'MODE_MANUAL' | 'MODE_AUTO';

export const VOICE: Readonly<Record<VoiceCode, string>> = {
  PERSON_STOP: '사람이 감지되어 정지합니다',
  OBSTACLE_STOP: '앞에 물건이 있어 정지합니다',
  RESUME: '다시 출발합니다',
  LOAD_FAILED: '적재할 물건이 없어 운반을 마칩니다',
  SAFE_STOP: '센서 연결이 끊겨 정지합니다',
  MODE_MANUAL: '수동 모드입니다',
  MODE_AUTO: '자동 모드입니다',
};

export function voiceTone(code: VoiceCode): Tone {
  if (code === 'RESUME') return 'go';
  if (code === 'LOAD_FAILED' || code === 'SAFE_STOP') return 'fault';
  return 'alert';
}

export type PriorityKey = 'SAFE' | 'DETECT' | 'FIST' | 'LOAD' | 'SIGN' | 'ARRIVE' | 'MANUAL' | 'PID';

export interface PriorityRule {
  readonly key: PriorityKey;
  readonly label: string;
  readonly scope: string;
}

export const PRIORITY_RULES: readonly PriorityRule[] = [
  { key: 'SAFE', label: '안전 정지', scope: '입력 끊김' },
  { key: 'DETECT', label: '사람·물건 감지 정지', scope: '공통' },
  { key: 'FIST', label: '주먹 정지', scope: '공통' },
  { key: 'LOAD', label: '적재 중 정지 고정', scope: '속도 0' },
  { key: 'SIGN', label: '정지 표지판', scope: '자동' },
  { key: 'ARRIVE', label: '스테이션 도착 정지', scope: '자동' },
  { key: 'MANUAL', label: '수동 조종 명령', scope: '수동' },
  { key: 'PID', label: '라인 주행 PID', scope: '자동' },
];

const PRIORITY_BY_STATE: Partial<Record<StateCode, PriorityKey>> = {
  SAFE_STOP: 'SAFE', STOPPED_BY_PERSON: 'DETECT', STOPPED_BY_OBSTACLE: 'DETECT', STOPPED: 'FIST',
  LOADING: 'LOAD', STOP_SIGN_WAIT: 'SIGN', UNLOAD_WAIT: 'ARRIVE', IDLE: 'ARRIVE', MANUAL: 'MANUAL', FOLLOWING: 'PID',
};

export const priorityOf = (state: StateCode): PriorityKey | null => PRIORITY_BY_STATE[state] ?? null;
