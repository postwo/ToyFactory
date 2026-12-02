import { Panel, Pill, type PillKind } from '../../../shared/ui';
import type { Gate, GateResult } from '../domain/gates';

const KIND: Readonly<Record<GateResult, PillKind>> = { pass: 'ok', retry: 'wait', fail: 'fail', wait: 'idle' };
const ICON: Readonly<Record<GateResult, string>> = { pass: '✓', retry: '↻', fail: '✕', wait: '…' };

export function GatePanel({ gates, round }: { readonly gates: readonly Gate[]; readonly round?: number }) {
  return (
    <Panel title="품질 게이트" label="품질 게이트" note={round ? `라운드 ${round} · 측정값 / 기준` : '측정값 / 기준'} className="qpanel">
      <ul className="qg">
        {gates.map((gate) => {
          const [value, limit] = gate.value.split(' / ');
          return (
            <li key={gate.label}>
              <span>{gate.label}</span>
              <span className="v">{value} <small>/ {limit}</small></span>
              <span className={`result-${gate.result}`}><Pill kind={KIND[gate.result]}>{ICON[gate.result]} {gate.resultText}</Pill></span>
            </li>
          );
        })}
      </ul>
    </Panel>
  );
}
