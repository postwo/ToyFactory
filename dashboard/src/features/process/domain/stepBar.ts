import type { ProcessState } from './processState';
import { STEPS, type ProcessStep } from './steps';

export type StepStatus = 'done' | 'current' | 'todo';

/** 현재 단계의 색. owner 는 담당(FR5/LIMO/시스템) 색을 씁니다. */
export type StepTone = 'owner' | 'warn' | 'fail' | 'person';

export interface StepCell {
  readonly step: ProcessStep;
  readonly status: StepStatus;
  readonly tone: StepTone;
}

function currentTone(state: ProcessState): StepTone {
  if (state.mode === 'ESTOP') return 'fail';
  // 실행이 멈춰 끝난 단계는 빨갛게 남깁니다.
  if (state.mode === 'IDLE' && state.stopped) return 'fail';
  if (state.mode === 'PAUSED') return 'warn';
  if (state.personStop) return 'person';
  if (state.issue === 'PACK_RETRY') return 'warn';
  return state.issue ? 'fail' : 'owner';
}

/** 진행 바 12칸. 대기 중이면 모두 남은 단계, 완료면 모두 끝난 단계입니다. */
export function stepCells(state: ProcessState): StepCell[] {
  const tone = currentTone(state);
  return STEPS.map((step) => {
    const status: StepStatus = state.mode === 'DONE' ? 'done'
      : state.step === null || step.no > state.step ? 'todo'
        : step.no < state.step ? 'done' : 'current';
    return { step, status, tone: status === 'current' ? tone : 'owner' };
  });
}
