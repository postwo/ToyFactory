/*
 * 단계별 타임라인(명세 3-3). 사건이 온 시각의 차이로 단계 시간을 계산합니다.
 * 단계를 바꾸는 사건이 없는 단계(8. 뚜껑 열기)는 앞 단계의 시간에 들어갑니다.
 */
import type { EventCode, ProcessEvent, Round } from './events';
import type { ProcessState } from './processState';
import { stepOf, type StepNo, type StepOwner } from './steps';

export interface TimelineSegment {
  readonly round: Round;
  readonly step: StepNo;
  readonly start: number;
  /** 지금 하는 단계는 null */
  readonly end: number | null;
}

export interface TimelineMark {
  readonly time: number;
  readonly label: string;
}

export interface TimelineRecord {
  /** 가로축의 0 이 되는 시각(ms) */
  readonly origin: number;
  /** 시작 사건을 못 보고 중간부터 기록했으면 true */
  readonly partial: boolean;
  readonly segments: readonly TimelineSegment[];
  readonly marks: readonly TimelineMark[];
}

export const MARK_TEXT: Partial<Readonly<Record<EventCode, string>>> = {
  PACK_RETRY: '패킹 재시도',
  PERSON_STOP: '사람 감지',
  MATCH_FAIL: '물품 불일치',
  OPERATOR_PAUSE: '작업자 정지',
  ESTOP_BUTTON: '비상 정지',
  RUN_STOPPED: '키팅 멈춤',
  TWIN_LAG: '동기화 지연',
  TWIN_STALE: '데이터 끊김',
};

function close(segments: readonly TimelineSegment[], time: number): TimelineSegment[] {
  return segments.map((segment) => (segment.end === null ? { ...segment, end: time } : segment));
}

/** 사건 하나를 반영한 뒤의 기록. state 는 그 사건까지 반영한 공정 상태입니다. */
export function recordTimeline(record: TimelineRecord | null, event: ProcessEvent, state: ProcessState): TimelineRecord | null {
  const started = event.code === 'OPERATOR_START' && state.startedAt === event.time;
  if (!started && !record && (state.mode === 'IDLE' || state.step === null)) return null;
  const base: TimelineRecord = !started && record
    ? record
    : { origin: event.time, partial: !started, segments: [], marks: [] };
  const label = MARK_TEXT[event.code];
  const marks = label ? [...base.marks, { time: event.time, label }] : base.marks;
  // 끝난 실행이나 대기 중에 온 사건은 막대를 바꾸지 않습니다.
  if (state.mode === 'DONE' || state.mode === 'ESTOP' || event.code === 'RUN_STOPPED') {
    return { ...base, marks, segments: close(base.segments, state.endedAt ?? event.time) };
  }
  if (state.mode === 'IDLE' || state.step === null) return { ...base, marks };
  const open = base.segments.find((segment) => segment.end === null);
  if (open && open.step === state.step && open.round === state.round) return { ...base, marks };
  const next: TimelineSegment = { round: state.round, step: state.step, start: event.time, end: null };
  return { ...base, marks, segments: [...close(base.segments, event.time), next] };
}

export type BlockStatus = 'done' | 'current' | 'predicted';

export interface TimelineBlock {
  readonly round: Round;
  readonly step: StepNo;
  readonly status: BlockStatus;
  /** 시작부터의 초 */
  readonly startS: number;
  readonly endS: number;
}

export interface LongestStep {
  readonly step: StepNo;
  /** 그 라운드에서 끝내지 못했으면 null */
  readonly roundSeconds: readonly [number | null, number | null];
}

export interface TimelineLayout {
  readonly axisS: number;
  readonly ticksS: readonly number[];
  readonly lanes: Readonly<Record<Exclude<StepOwner, 'system'>, readonly TimelineBlock[]>>;
  readonly marks: readonly { readonly atS: number; readonly label: string }[];
  readonly round2AtS: number | null;
  readonly longest: LongestStep | null;
}

export const AXIS_MIN_S = 16 * 60;
export const TICK_S = 2 * 60;

type Totals = Map<string, number>;

const key = (round: Round, step: StepNo) => `${round}:${step}`;

/** 끝난 막대의 (라운드, 단계)별 합 */
function totals(segments: readonly TimelineSegment[]): Totals {
  const sum: Totals = new Map();
  segments.forEach(({ round, step, start, end }) => {
    if (end !== null) sum.set(key(round, step), (sum.get(key(round, step)) ?? 0) + (end - start));
  });
  return sum;
}

/** 2라운드의 남은 단계는 1라운드에 걸린 시간으로 어림합니다. 앞 기록이 없으면 그리지 않습니다. */
function predicted(segments: readonly TimelineSegment[], now: number): TimelineSegment[] {
  const open = segments.find((segment) => segment.end === null);
  if (!open || open.round !== 2) return [];
  const first = totals(segments.filter((segment) => segment.round === 1));
  let cursor = Math.max(now, open.start + (first.get(key(1, open.step)) ?? 0));
  const blocks: TimelineSegment[] = [];
  for (let no = open.step + 1; no <= 12; no += 1) {
    const step = no as StepNo;
    const duration = first.get(key(1, step));
    if (!duration) continue;
    blocks.push({ round: 2, step, start: cursor, end: cursor + duration });
    cursor += duration;
  }
  return blocks;
}

function longestStep(segments: readonly TimelineSegment[]): LongestStep | null {
  const sum = totals(segments.filter((segment) => stepOf(segment.step).owner !== 'system'));
  let longest: [string, number] | null = null;
  for (const entry of sum) if (!longest || entry[1] > longest[1]) longest = entry;
  if (!longest || longest[1] <= 0) return null;
  const step = Number(longest[0].split(':')[1]) as StepNo;
  const seconds = (round: Round) => {
    const value = sum.get(key(round, step));
    return value === undefined ? null : value / 1000;
  };
  return { step, roundSeconds: [seconds(1), seconds(2)] };
}

export function layoutTimeline(record: TimelineRecord, now: number): TimelineLayout {
  const toS = (time: number) => (time - record.origin) / 1000;
  const lanes: Record<Exclude<StepOwner, 'system'>, TimelineBlock[]> = { fr5: [], limo: [] };
  const add = (segment: TimelineSegment, status: BlockStatus) => {
    const { owner } = stepOf(segment.step);
    if (owner === 'system') return;
    lanes[owner].push({
      round: segment.round, step: segment.step, status, startS: toS(segment.start), endS: toS(segment.end ?? now),
    });
  };
  record.segments.forEach((segment) => add(segment, segment.end === null ? 'current' : 'done'));
  const ahead = predicted(record.segments, now);
  ahead.forEach((segment) => add(segment, 'predicted'));

  const last = Math.max(
    0,
    ...[...lanes.fr5, ...lanes.limo].map((block) => block.endS),
    ...record.marks.map((mark) => toS(mark.time)),
  );
  const axisS = Math.max(AXIS_MIN_S, Math.ceil(last / TICK_S) * TICK_S);
  const round2 = record.segments.find((segment) => segment.round === 2);
  return {
    axisS,
    ticksS: Array.from({ length: axisS / TICK_S + 1 }, (_, i) => i * TICK_S),
    lanes,
    marks: record.marks.map((mark) => ({ atS: toS(mark.time), label: mark.label })),
    round2AtS: round2 ? toS(round2.start) : null,
    longest: longestStep(record.segments),
  };
}
