import type { StepCell, StepTone } from '../domain/stepBar';
import { shownNo, stepName } from '../domain/steps';

/** 현재 칸의 모양. alarm 은 비상 정지입니다. */
const CURRENT_CLASS: Readonly<Record<StepTone, string>> = { owner: 'run', warn: 'pause', fail: 'fail', person: 'pause' };

export function StepBar({ cells, alarm = false }: { readonly cells: readonly StepCell[]; readonly alarm?: boolean }) {
  return (
    <ol className="progress" aria-label="공정 단계">
      {cells.map(({ step, status, tone }) => {
        const state = status === 'current' ? ` cur ${alarm ? 'alarm' : CURRENT_CLASS[tone]}` : status === 'done' ? ' done' : '';
        return (
          <li
            key={step.no} className={`pstep${state}`} title={`${stepName(step.no)} · ${step.ownerLabel}`}
            aria-current={status === 'current' ? 'step' : undefined}
          >
            <span className="n">{shownNo(step.no)}</span>
            <span className="nm">{step.title}</span>
            <span className="ow">{step.ownerLabel}</span>
          </li>
        );
      })}
    </ol>
  );
}
