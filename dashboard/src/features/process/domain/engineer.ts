/* 엔지니어 모드 패널에 보여 줄 내용(명세 3-3). 아직 받는 곳이 없는 값은 화면에서 — 로 둡니다. */
import { formatClock } from '../../../shared/lib/math';
import type { EventCode, ProcessEvent } from './events';
import type { ProcessState } from './processState';

export interface PriorityRule {
  readonly label: string;
  readonly scope: string;
}

/** LIMO 정지·주행 우선순위. 위에 있을수록 먼저입니다. */
export const PRIORITY_RULES: readonly PriorityRule[] = [
  { label: '안전 정지 (비상 정지)', scope: '입력 끊김' },
  { label: '사람·물건 감지 정지', scope: '공통' },
  { label: '작업자 정지', scope: '공통' },
  { label: '적재 중 정지 고정', scope: '속도 0' },
  { label: '정지 표지판', scope: '자동' },
  { label: '스테이션 도착 정지', scope: '자동' },
  { label: '수동 조종 명령', scope: '수동' },
  { label: '라인 주행 PID', scope: '자동' },
];

/** 지금 이기는 규칙의 번호(1 부터). 사건만으로 알 수 없으면 null */
export function activeRule(state: ProcessState): number | null {
  if (state.mode === 'ESTOP') return 1;
  if (state.mode === 'IDLE' || state.mode === 'DONE') return null;
  if (state.personStop) return 2;
  if (state.mode === 'PAUSED') return 3;
  if (state.step === 5) return 4;
  if (state.step === 6) return 8;
  if (state.step === 7) return 6;
  return null;
}

export const METRICS = [
  { label: '라인 오차', hint: '-1 왼쪽 … +1 오른쪽' },
  { label: 'YOLO 지연', hint: '끊김 기준 1 s' },
  { label: '웹캠', hint: 'fps · 15 미만 경고' },
] as const;

export interface ReceptionTopic {
  readonly name: string;
  /** 이 시간(초) 넘게 새 값이 없으면 끊김 */
  readonly limitS: number;
  readonly unityInput: boolean;
}

export const RECEPTION_TOPICS: readonly ReceptionTopic[] = [
  { name: '/operator_command', limitS: 2.0, unityInput: false },
  { name: '/detections', limitS: 1.0, unityInput: false },
  { name: '/line_error', limitS: 0.5, unityInput: false },
  { name: '/station', limitS: 0.5, unityInput: false },
  { name: '/arm_status', limitS: 2.0, unityInput: false },
  { name: '/fr5/joint_states', limitS: 1.0, unityInput: true },
  { name: '/fr5/gripper_position', limitS: 1.0, unityInput: true },
  { name: '/odometry/filtered', limitS: 1.0, unityInput: true },
];

export const EVENT_TEXT: Readonly<Record<EventCode, string>> = {
  OPERATOR_START: '작업 시작',
  CARD_PARSED: '카드 인식 완료',
  ITEM_PACKED: '물품 담음',
  KITTING_DONE: '키팅 완료',
  PACKING: '패킹 검사 시작',
  PACK_CHECK_FAIL: '패킹 검사 실패',
  PACK_RETRY: '패킹 재시도',
  PACK_FAIL: '패킹 3회 실패',
  PACK_OK: '패킹 검사 통과',
  LOADED: '적재 완료',
  DRIVING: '자동 주행 시작',
  ARRIVED: '도착 정지',
  LID_OPEN: '뚜껑 열기 완료',
  MATCH_FAIL: '물품 불일치',
  MATCH_OK: '물품 확인 통과',
  SKEWERING: '꼬챙이 꽂기 시작',
  ITEM_SKEWERED: '물품 꽂음',
  ALL_SKEWERED: '꼬챙이 꽂기 완료',
  DONE: '전체 완료',
  PERSON_STOP: '사람 감지 정지',
  PERSON_CLEARED: '사람 감지 해제',
  OPERATOR_PAUSE: '작업자 정지',
  OPERATOR_RESUME: '작업 재개',
  ESTOP_BUTTON: '비상 정지',
};

export interface LogRow {
  readonly time: string;
  readonly code: EventCode;
  readonly text: string;
}

/** 하루 중 시각 HH:MM:SS. 언어 설정에 따라 모양이 바뀌지 않게 직접 만듭니다. */
function clockOfDay(ms: number): string {
  const date = new Date(ms);
  return [date.getHours(), date.getMinutes(), date.getSeconds()].map((part) => String(part).padStart(2, '0')).join(':');
}

/** 받은 순서의 반대(최신 순)로 온 기록을 표의 줄로 바꿉니다. 이번 실행의 사건은 시작부터의 경과로 보여 줍니다. */
export function logRows(history: readonly ProcessEvent[], startedAt: number | null): LogRow[] {
  return history.map(({ time, code, fruit }) => ({
    time: startedAt !== null && time >= startedAt ? formatClock((time - startedAt) / 1000) : clockOfDay(time),
    code,
    text: fruit ? `${EVENT_TEXT[code]} · ${fruit}` : EVENT_TEXT[code],
  }));
}
