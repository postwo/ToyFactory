import type { StepCell } from '../domain/stepBar';

const LEGEND = [['fr5', 'FR5'], ['limo', 'LIMO'], ['system', '작업자·시스템']] as const;

export function StepBar({ cells }: { readonly cells: readonly StepCell[] }) {
  return (
    <section className="p-card p-steps" aria-label="공정 12단계">
      <div className="p-steps-head">
        <b>공정 12단계</b>
        <div className="p-legend">
          {LEGEND.map(([owner, label]) => <span key={owner} className={`owner-${owner}`}><i />{label}</span>)}
        </div>
      </div>
      <div className="p-steps-scroll">
        <ol>
          {cells.map(({ step, status, tone }) => (
            <li
              key={step.no}
              className={`owner-${step.owner} is-${status} tone-${tone}`}
              aria-current={status === 'current' ? 'step' : undefined}
            >
              <i />
              <span className="p-step-name"><em>{step.no}</em> {step.title}</span>
              <small>{step.ownerLabel}</small>
            </li>
          ))}
        </ol>
      </div>
    </section>
  );
}
