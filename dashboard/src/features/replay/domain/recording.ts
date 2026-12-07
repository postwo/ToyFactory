/* 녹화(명세 5-1)의 자료 모양과 규칙 */

export interface RecordedMessage {
  /** 대시보드가 받은 시각(ms) */
  readonly t: number;
  readonly topic: string;
  readonly msg: unknown;
}

/** running: 끝 사건을 아직 못 받음 · interrupted: 끝 사건 없이 다음 작업이 시작됨 */
export type RunResult = 'running' | 'done' | 'estop' | 'interrupted';

export interface RunEvent {
  readonly t: number;
  readonly label: string;
}

export interface RunMeta {
  readonly id: string;
  readonly startedAt: number;
  /** 마지막으로 저장한 시각. 진행 중이어도 채웁니다. */
  readonly endedAt: number;
  readonly cardId: string | null;
  readonly result: RunResult;
  readonly events: readonly RunEvent[];
  /** 재현 화면을 보느라 녹화를 멈춘 구간이 있으면 true */
  readonly gaps: boolean;
}

export interface RecordTopic {
  readonly topic: string;
  readonly type: string;
  /** 이 간격(ms)보다 자주 온 값은 버립니다. 0 이면 모두 남깁니다. */
  readonly minIntervalMs: number;
  /** true 면 도착한 시각만 남깁니다(속도만 필요한 토픽) */
  readonly timeOnly?: boolean;
}

export const RECORD_INTERVAL_MS = 100;
export const CAMERA_INTERVAL_MS = 1000;

/** 사건으로 이동할 때 이만큼 앞에서 시작합니다. */
export const LEAD_MS = 5000;

export const RESULT_TEXT: Readonly<Record<RunResult, string>> = {
  running: '끝 기록 없음', done: '완료', estop: '비상 정지', interrupted: '중단',
};

/** 실행의 길이(ms) */
export const runDuration = (run: RunMeta): number => Math.max(0, run.endedAt - run.startedAt);

/** 사건 5초 전의 재생 위치(실행 시작부터의 ms) */
export const positionBefore = (run: RunMeta, event: RunEvent): number => Math.max(0, event.t - run.startedAt - LEAD_MS);

/** 실행을 열었을 때의 재생 위치. 사건이 없으면 처음 */
export function openingPosition(run: RunMeta): number {
  const first = run.events[0];
  return first ? positionBefore(run, first) : 0;
}

const pad = (value: number) => String(value).padStart(2, '0');

/** 월-일 시:분 */
export function runLabel(startedAt: number): string {
  const date = new Date(startedAt);
  return `${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
}
