/* 품질 게이트 4줄(명세 3-2): 측정값 / 기준 · 결과. 값이 없으면 — 와 대기. */
import { LINE_LENGTH } from './cards';
import type { ProcessState } from './processState';
import { PACK_GAP_LIMIT_MM, PACK_RETRY_LIMIT } from './viewModel';

export const LID_TILT_LIMIT_DEG = 3;
export const STOP_ERROR_LIMIT_M = 0.05;

export type GateResult = 'pass' | 'retry' | 'fail' | 'wait';

export interface Gate {
  readonly label: string;
  readonly value: string;
  readonly result: GateResult;
  readonly resultText: string;
}

type Verdict = readonly [GateResult, string];

const PASS: Verdict = ['pass', '통과'];
const WAIT: Verdict = ['wait', '대기'];
const OVER: Verdict = ['fail', '초과'];

const gate = (label: string, value: string, [result, resultText]: Verdict): Gate => ({ label, value, result, resultText });

const number = (value: number | undefined, digits: number): string => (value === undefined ? '—' : value.toFixed(digits));

function gapVerdict(state: ProcessState): Verdict {
  if (state.issue === 'PACK_FAIL') return ['fail', `실패 ${PACK_RETRY_LIMIT}/${PACK_RETRY_LIMIT}`];
  if (state.issue === 'PACK_RETRY') {
    const retry = state.measurements.retry;
    return ['retry', retry === undefined ? '재시도' : `재시도 ${retry}/${PACK_RETRY_LIMIT}`];
  }
  return state.packPassed ? PASS : WAIT;
}

/** 기울기 값이 오지 않았으면 통과라고 하지 않습니다. */
function tiltVerdict(state: ProcessState): Verdict {
  const tilt = state.measurements.tiltDeg;
  if (tilt === undefined) return WAIT;
  if (Math.abs(tilt) > LID_TILT_LIMIT_DEG) return OVER;
  return state.packPassed ? PASS : WAIT;
}

function stopVerdict(error: number | undefined): Verdict {
  if (error === undefined) return WAIT;
  return Math.abs(error) <= STOP_ERROR_LIMIT_M ? PASS : OVER;
}

function matching(state: ProcessState): Gate {
  const label = '물품 매칭';
  if (state.issue === 'MATCH_FAIL') {
    const missing = Object.values(state.items).filter((progress) => progress === 'missing').length;
    const matched = missing ? String(LINE_LENGTH - missing) : '—';
    return gate(label, `${matched} / ${LINE_LENGTH}`, ['fail', '불일치']);
  }
  const passed = state.matchedRounds.includes(state.round);
  return gate(label, `${passed ? LINE_LENGTH : '—'} / ${LINE_LENGTH}`, passed ? PASS : WAIT);
}

export function qualityGates(state: ProcessState): Gate[] {
  const { gapMm, tiltDeg, stopErrorM } = state.measurements;
  return [
    gate('패킹 틈', `${number(gapMm, 1)} / ${PACK_GAP_LIMIT_MM} mm`, gapVerdict(state)),
    gate('뚜껑 기울기', `${number(tiltDeg, 1)} / ${LID_TILT_LIMIT_DEG} °`, tiltVerdict(state)),
    gate('도착 정지 오차', `${number(stopErrorM, 2)} / ${STOP_ERROR_LIMIT_M} m`, stopVerdict(stopErrorM)),
    matching(state),
  ];
}
