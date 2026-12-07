import type { EventCode, FruitId, Measurements, ProcessEvent, Round } from './events';
import type { StepNo } from './steps';

/* 사건을 차례로 받아 지금 공정 상태를 만드는 순수 함수들. 시간은 항상 밖에서 받습니다. */

export type ProcessMode = 'IDLE' | 'RUNNING' | 'PAUSED' | 'ESTOP' | 'DONE';

export type ProcessIssue = 'PACK_RETRY' | 'PACK_FAIL' | 'MATCH_FAIL';

/** 로봇이 알려 준 물품 하나의 진행. 받지 못한 물품은 항목이 없습니다. */
export type ItemProgress = 'packed' | 'missing' | 'skewered';

export interface ProcessState {
  readonly mode: ProcessMode;
  /** 시작 전에는 null */
  readonly step: StepNo | null;
  readonly round: Round;
  /** 시작 사건을 못 봤으면 null (실행 중에 화면을 연 경우) */
  readonly startedAt: number | null;
  readonly endedAt: number | null;
  readonly issue: ProcessIssue | null;
  readonly personStop: boolean;
  readonly measurements: Measurements;
  /** 이번 라운드의 패킹 검사를 통과했으면 true */
  readonly packPassed: boolean;
  /** 두 라운드의 과일은 겹치지 않아 과일 ID 하나로 구분합니다. */
  readonly items: Readonly<Partial<Record<FruitId, ItemProgress>>>;
  /** 마지막 불일치의 과일. 알려 주지 않았으면 null */
  readonly missingFruit: FruitId | null;
  /** 물품 확인을 통과한 라운드 */
  readonly matchedRounds: readonly Round[];
  /** 이번 라운드 키트박스의 칸(1~5)에 넣은 물품. 칸 번호를 알려 준 것만 있습니다. */
  readonly kitSlots: Readonly<Partial<Record<number, FruitId>>>;
  /** 실행이 중간에 멈춰 끝났으면 그 이유. 다시 시작하면 지웁니다. */
  readonly stopped: RunStop | null;
}

export interface RunStop {
  readonly reason: string;
  readonly code: string | null;
}

export const INITIAL_STATE: ProcessState = {
  mode: 'IDLE', step: null, round: 1, startedAt: null, endedAt: null, issue: null, personStop: false, measurements: {},
  packPassed: false, items: {}, missingFruit: null, matchedRounds: [], kitSlots: {}, stopped: null,
};

/** 진행 사건을 받은 뒤의 단계 */
const STEP_AFTER: Partial<Readonly<Record<EventCode, StepNo>>> = {
  CARD_PARSED: 3,
  // 적재는 재료를 키트박스 칸에 놓는 것입니다. 놓을 때마다 ITEM_PACKED 가 옵니다.
  ITEM_PACKED: 4,
  KITTING_DONE: 5,
  PACKING: 5,
  PACK_CHECK_FAIL: 5,
  PACK_RETRY: 5,
  PACK_FAIL: 5,
  PACK_OK: 5,
  LOADED: 6,
  DRIVING: 6,
  ARRIVED: 7,
  LID_OPEN: 9,
  MATCH_FAIL: 9,
  MATCH_OK: 10,
  SKEWERING: 10,
  ITEM_SKEWERED: 10,
  ALL_SKEWERED: 11,
  DONE: 12,
};

const RETURN_STEP: StepNo = 11;

function issueAfter(previous: ProcessIssue | null, code: EventCode): ProcessIssue | null {
  switch (code) {
    case 'PACK_CHECK_FAIL':
    case 'PACK_RETRY':
      return 'PACK_RETRY';
    case 'PACK_FAIL':
      return 'PACK_FAIL';
    case 'MATCH_FAIL':
      return 'MATCH_FAIL';
    case 'PACKING':
      // 재시도 중의 '패킹' 은 재시도 표시를 지우지 않습니다. 작업자 확인 뒤의 재검사만 지웁니다.
      return previous === 'PACK_FAIL' ? null : previous;
    default:
      return STEP_AFTER[code] === undefined ? previous : null;
  }
}

function personStopAfter(previous: boolean, code: EventCode): boolean {
  if (code === 'PERSON_STOP') return true;
  if (code === 'PERSON_CLEARED' || code === 'DRIVING' || code === 'ARRIVED') return false;
  return previous;
}

/** 새 값이 있는 항목만 덮어씁니다. */
function merge(previous: Measurements, event: ProcessEvent): Measurements {
  const { gapMm, tiltDeg, stopErrorM, retry, itemNo } = event;
  const next = Object.entries({ gapMm, tiltDeg, stopErrorM, retry, itemNo }).filter(([, value]) => value !== undefined);
  // 통과한 뒤에 실패했던 때의 틈·기울기가 남으면 통과 값처럼 보입니다.
  const base: Measurements = event.code === 'PACK_OK' ? { ...previous, gapMm: undefined, tiltDeg: undefined } : previous;
  return next.length ? { ...base, ...Object.fromEntries(next) } : base;
}

function packPassedAfter(previous: boolean, code: EventCode): boolean {
  if (code === 'PACK_OK') return true;
  return code === 'PACK_CHECK_FAIL' || code === 'PACK_RETRY' || code === 'PACK_FAIL' ? false : previous;
}

const ITEM_AFTER: Partial<Readonly<Record<EventCode, ItemProgress>>> = {
  ITEM_PACKED: 'packed',
  MATCH_FAIL: 'missing',
  ITEM_SKEWERED: 'skewered',
};

type ItemState = Pick<ProcessState, 'items' | 'missingFruit' | 'matchedRounds'>;

function itemsAfter(state: ProcessState, event: ProcessEvent, round: Round): ItemState {
  const { missingFruit, matchedRounds } = state;
  if (event.code === 'MATCH_OK') {
    // 확인을 통과했으면 '없음' 표시는 더 이상 맞지 않습니다.
    const items = Object.fromEntries(Object.entries(state.items).filter(([, progress]) => progress !== 'missing'));
    return { items, missingFruit: null, matchedRounds: matchedRounds.includes(round) ? matchedRounds : [...matchedRounds, round] };
  }
  const progress = ITEM_AFTER[event.code];
  const items = progress && event.fruit ? { ...state.items, [event.fruit]: progress } : state.items;
  return { items, missingFruit: event.code === 'MATCH_FAIL' ? event.fruit ?? null : missingFruit, matchedRounds };
}

/** 라운드 번호가 오면 그대로 쓰고, 없으면 반납 단계 뒤에 앞 단계가 오는 것으로 판단합니다. */
function roundAfter(state: ProcessState, event: ProcessEvent, step: StepNo | null): Round {
  if (event.round) return event.round;
  const wrapped = state.step !== null && step !== null && state.step >= RETURN_STEP && step < RETURN_STEP;
  return wrapped ? 2 : state.round;
}

function progress(state: ProcessState, event: ProcessEvent): ProcessState {
  const step = STEP_AFTER[event.code] ?? state.step;
  const round = roundAfter(state, event, step);
  const kept = round === state.round ? state.measurements : {};
  const done = event.code === 'DONE';
  // 라운드가 바뀌면 새 키트박스입니다.
  const slots = round === state.round ? state.kitSlots : {};
  const kitSlots = event.code === 'ITEM_PACKED' && event.fruit && event.slot ? { ...slots, [event.slot]: event.fruit } : slots;
  return {
    ...state,
    mode: done ? 'DONE' : state.mode === 'IDLE' ? 'RUNNING' : state.mode,
    step,
    round,
    endedAt: done ? event.time : state.endedAt,
    issue: issueAfter(state.issue, event.code),
    personStop: !done && personStopAfter(state.personStop, event.code),
    measurements: merge(kept, event),
    packPassed: packPassedAfter(round === state.round && state.packPassed, event.code),
    kitSlots,
    ...itemsAfter(state, event, round),
  };
}

export function reduceProcess(state: ProcessState, event: ProcessEvent): ProcessState {
  // 비상 정지는 사건으로는 풀리지 않고 리셋(acknowledgeReset)으로만 풉니다.
  if (state.mode === 'ESTOP') return state;

  if (event.code === 'ESTOP_BUTTON') {
    return { ...state, mode: 'ESTOP', endedAt: state.endedAt ?? event.time };
  }
  if (event.code === 'RUN_STOPPED') {
    // 실행이 멈춰 끝났습니다. 대기로 돌아가 다시 시작할 수 있게 하고, 어디까지 했는지는 그대로 보여 줍니다.
    const stopped = { reason: event.reason ?? '이유를 받지 못함', code: event.stopCode ?? null };
    const running = state.mode === 'RUNNING' || state.mode === 'PAUSED';
    return { ...state, mode: 'IDLE', endedAt: running ? state.endedAt ?? event.time : state.endedAt, issue: null, personStop: false, stopped };
  }
  if (event.code === 'OPERATOR_START') {
    // 진행 중에 다시 온 시작은 무시합니다.
    if (state.mode === 'RUNNING' || state.mode === 'PAUSED') return state;
    return { ...INITIAL_STATE, mode: 'RUNNING', step: 2, startedAt: event.time };
  }
  if (state.mode === 'DONE') return state;
  if (event.code === 'OPERATOR_PAUSE') return state.mode === 'RUNNING' ? { ...state, mode: 'PAUSED' } : state;
  if (event.code === 'OPERATOR_RESUME') return state.mode === 'PAUSED' ? { ...state, mode: 'RUNNING' } : state;
  // 시작 전에 단계가 없는 사건(사람 감지 등)만 오면 공정이 도는 것으로 보지 않습니다.
  if (state.mode === 'IDLE' && STEP_AFTER[event.code] === undefined) return state;
  return progress(state, event);
}

/** 작업자가 완성품 회수를 확인하면 대기로 돌아갑니다. */
export const acknowledgeDone = (state: ProcessState): ProcessState => (state.mode === 'DONE' ? INITIAL_STATE : state);

/** 메인 서버가 비상 정지 해제를 확인하면 처음 상태로 돌아갑니다. */
export const acknowledgeReset = (state: ProcessState): ProcessState => (state.mode === 'ESTOP' ? INITIAL_STATE : state);

/** 시작 사건부터 흐른 시간(초). 알 수 없으면 null */
export function elapsedSeconds(state: ProcessState, now: number): number | null {
  if (state.startedAt === null) return null;
  return Math.max(0, ((state.endedAt ?? now) - state.startedAt) / 1000);
}
