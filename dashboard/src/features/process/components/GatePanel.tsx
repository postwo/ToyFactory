import type { Gate } from '../domain/gates';

export function GatePanel({ gates }: { readonly gates: readonly Gate[] }) {
  return (
    <section className="p-card p-panel" aria-label="품질 게이트">
      <h3>품질 게이트 <small>측정값 / 기준</small></h3>
      <ul className="p-rows p-gates">
        {gates.map((gate) => (
          <li key={gate.label}>
            <span>{gate.label}</span>
            <code>{gate.value}</code>
            <b className={`result-${gate.result}`}>{gate.resultText}</b>
          </li>
        ))}
      </ul>
    </section>
  );
}
