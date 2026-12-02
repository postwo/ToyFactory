import { formatClock } from '../../../shared/lib/math';
import type { OperatorCommand } from './events';
import { elapsedSeconds, type ProcessState, type RunStop } from './processState';
import { stepOf, type StepNo } from './steps';

/* 공정 상태를 배너·할 일·제어 버튼의 문구로 바꿉니다. 문구는 목업을 따릅니다. */

export const PACK_GAP_LIMIT_MM = 5;
export const PACK_RETRY_LIMIT = 3;

/** 배너 배경을 고르는 분류 */
export type BannerKind = 'idle' | 'running' | 'warn' | 'fail' | 'person' | 'estop' | 'done';

export interface BannerView {
  readonly kind: BannerKind;
  readonly title: string;
  readonly code: string;
  readonly next: string | null;
  /** 정해진 안내 문구가 없으면 null */
  readonly voice: string | null;
}

export interface TaskAction {
  readonly label: string;
  readonly command: OperatorCommand;
}

export interface TaskView {
  /** 작업자가 해야 할 일이 있으면 true */
  readonly active: boolean;
  readonly title: string;
  readonly detail: string;
  readonly action: TaskAction | null;
}

/** RESET 은 /operator_command 가 아니라 메인 서버의 비상 정지 해제입니다. */
export type ControlButton = Extract<OperatorCommand, 'START' | 'PAUSE' | 'RESUME'> | 'RESET' | null;

export interface ProcessView {
  readonly banner: BannerView;
  readonly task: TaskView;
  /** 상단 제어 버튼 */
  readonly control: ControlButton;
}

const NO_TASK: TaskView = {
  active: false, title: '자동 진행 중 — 할 일 없음', detail: '작업자가 해야 할 일이 생기면 여기에 표시됩니다', action: null,
};

const task = (title: string, detail: string, action: TaskAction | null = null): TaskView => ({ active: true, title, detail, action });

const STEP_BANNERS: Partial<Readonly<Record<StepNo, { readonly title?: string; readonly voice: string }>>> = {
  5: { title: '5. 패킹 — 뚜껑 덮고 틈·기울기 검사', voice: '박스를 포장하고 있습니다' },
  10: { voice: '꼬챙이에 꽂고 있습니다' },
};

const stepName = (step: StepNo): string => `${step}. ${stepOf(step).title}`;

const gapText = (state: ProcessState): string => {
  const gap = state.measurements.gapMm;
  return `틈 ${gap === undefined ? '—' : gap.toFixed(1)} / ${PACK_GAP_LIMIT_MM} mm`;
};

/** 실행이 중간에 멈춰 끝난 뒤의 대기. 이유를 보여 주고, 확인한 뒤 다시 시작하게 합니다. */
function stoppedRun(stopped: RunStop): ProcessView {
  const code = stopped.code ? ` · ${stopped.code}` : '';
  return {
    banner: { kind: 'fail', title: '키팅 멈춤 — 다시 시작할 수 있음', code: `RUN_STOPPED${code}`, next: null, voice: '키팅이 멈췄습니다' },
    task: task(`키팅이 멈췄습니다: ${stopped.reason}`, '원인을 확인하고, 팔과 작업대를 정리한 뒤 상단의 시작을 누르세요'),
    control: 'START',
  };
}

function idle(state: ProcessState): ProcessView {
  if (state.stopped) return stoppedRun(state.stopped);
  return {
    banner: { kind: 'idle', title: '대기 중', code: 'IDLE · 시작을 누르면 카드 인식부터 진행', next: null, voice: '작업 준비가 완료되었습니다' },
    task: task('카드를 작업대에 올려주세요', '올린 뒤 상단의 시작을 누르면 FR5가 카드를 인식합니다'),
    control: 'START',
  };
}

// 로봇이 실제로 멈췄는지는 이 상태만으로 알 수 없으므로 멈췄다고 말하지 않습니다.
function estop(): ProcessView {
  return {
    banner: {
      kind: 'estop', title: '비상 정지', code: 'ESTOP · 로봇이 멈췄는지 눈으로 확인하세요',
      next: '위험 요인을 없앤 뒤 원인 확인 후 리셋을 누르면 대기 상태로 돌아갑니다.', voice: '비상 정지되었습니다',
    },
    task: task('위험 요인을 확인해 주세요', '로봇이 움직이면 물리 비상 정지 버튼을 누르세요. 안전하면 상단의 원인 확인 후 리셋을 누르세요'),
    control: 'RESET',
  };
}

function done(state: ProcessState): ProcessView {
  const total = elapsedSeconds(state, state.endedAt ?? 0);
  return {
    banner: {
      kind: 'done', title: '완료 — 꼬챙이 2개 모두 완성',
      code: total === null ? 'DONE' : `DONE · 총 ${formatClock(total)}`, next: null, voice: '모든 작업이 완료되었습니다',
    },
    task: task('완성된 꼬챙이 2개를 회수해 주세요', '회수한 뒤 새 카드를 올리면 다음 주문을 시작할 수 있습니다',
      { label: '회수 완료', command: 'ACK_COLLECTED' }),
    // 완료 상태에는 상단 버튼이 없습니다(명세 3-1). 회수를 확인하면 대기가 됩니다.
    control: null,
  };
}

function paused(state: ProcessState): ProcessView {
  const where = state.step === null ? '현재 지점' : stepName(state.step);
  return {
    banner: {
      kind: 'warn', title: `작업자 정지 — ${where}에서 멈춤`, code: 'PAUSED · OPERATOR_PAUSE',
      next: '재개를 누르면 멈춘 지점부터 이어서 진행합니다.', voice: '작업을 일시 정지합니다',
    },
    task: { active: false, title: '정지 중 — 재개를 누르면 이어서 진행', detail: '추가로 할 일은 없습니다', action: null },
    control: 'RESUME',
  };
}

function personStop(state: ProcessState): ProcessView {
  const where = state.step === null ? '' : ` · ${stepName(state.step)} 중`;
  return {
    banner: {
      kind: 'person', title: '사람 감지 정지 — LIMO 경로 위', code: `STOPPED_BY_PERSON${where} · 우선순위 2`,
      next: '경로에서 벗어나면 2초 뒤 자동으로 다시 출발합니다.', voice: '사람이 감지되어 정지합니다',
    },
    task: task('LIMO 경로에서 물러나 주세요', '감지가 사라지면 2초 뒤 자동 재개 · 버튼을 누를 필요 없음'),
    control: 'PAUSE',
  };
}

function packRetry(state: ProcessState): ProcessView {
  const retry = state.measurements.retry;
  const count = retry === undefined ? '' : ` · 재시도 ${retry}/${PACK_RETRY_LIMIT}`;
  return {
    banner: {
      kind: 'warn', title: '5. 패킹 — 틈 기준 초과, 다시 덮는 중', code: `PACK_RETRY · ${gapText(state)}${count}`,
      next: `자동으로 다시 덮고 재검사합니다. ${PACK_RETRY_LIMIT}번 실패하면 작업자 확인을 요청합니다.`, voice: '뚜껑을 다시 덮습니다',
    },
    task: {
      active: false, title: '자동 재시도 중 — 아직 할 일 없음',
      detail: `${PACK_RETRY_LIMIT}번 모두 실패하면 확인 요청이 여기에 뜹니다`, action: null,
    },
    control: 'PAUSE',
  };
}

function packFail(state: ProcessState): ProcessView {
  return {
    banner: {
      kind: 'fail', title: `패킹 검사 ${PACK_RETRY_LIMIT}회 실패 — 작업자 확인 필요`, code: `PACK_FAIL · ${gapText(state)}`,
      next: '뚜껑을 확인한 뒤 확인 완료를 누르면 다시 검사합니다.', voice: '작업자 확인이 필요합니다',
    },
    task: task('박스 뚜껑을 확인해 주세요', '뚜껑 사이에 걸린 물품이 없는지 보고, 바르게 덮어주세요',
      { label: '확인 완료 — 다시 검사', command: 'ACK_PACK_CHECK' }),
    control: 'PAUSE',
  };
}

function matchFail(state: ProcessState): ProcessView {
  const no = state.measurements.itemNo;
  // 과일 ID 가 오면 번호보다 먼저 씁니다.
  const item = state.missingFruit ? `${state.missingFruit} 물품` : no === undefined ? '물품' : `${no}번 물품`;
  return {
    banner: {
      kind: 'fail', title: `9. 물품 인식 — ${item}을 찾지 못함`, code: 'MATCH_FAIL · 꼬챙이 꽂기 보류',
      next: `${item}이 보이게 놓이면 다시 인식합니다.`, voice: '물품 하나가 인식되지 않습니다',
    },
    task: task(`${item}을 확인해 주세요`, '박스 안에서 다른 물품에 가려졌는지 보고, 없으면 보충해 주세요',
      { label: '조치 완료 — 다시 인식', command: 'ACK_MATCH' }),
    control: 'PAUSE',
  };
}

function running(state: ProcessState): ProcessView {
  const step = state.step;
  const banner = step === null ? undefined : STEP_BANNERS[step];
  return {
    banner: {
      kind: 'running',
      title: step === null ? '진행 중' : banner?.title ?? stepName(step),
      code: step === null ? 'RUNNING' : `RUNNING · ${stepOf(step).ownerLabel} 작업 중`,
      next: null,
      voice: banner?.voice ?? null,
    },
    task: NO_TASK,
    control: 'PAUSE',
  };
}

const ISSUE_VIEWS = { PACK_RETRY: packRetry, PACK_FAIL: packFail, MATCH_FAIL: matchFail } as const;

/** 우선순위: 비상 정지 > 완료·대기 > 작업자 정지 > 사람 감지 > 실패·재시도 > 진행 */
export function describeProcess(state: ProcessState): ProcessView {
  if (state.mode === 'ESTOP') return estop();
  if (state.mode === 'IDLE') return idle(state);
  if (state.mode === 'DONE') return done(state);
  if (state.mode === 'PAUSED') return paused(state);
  if (state.personStop) return personStop(state);
  return state.issue ? ISSUE_VIEWS[state.issue](state) : running(state);
}
