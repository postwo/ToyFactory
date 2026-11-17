import { CanvasView } from '../../../shared/canvas/CanvasView';
import { Bar, KeyValue, Sheet, StatusBadge } from '../../../shared/ui';
import { COMMANDS } from '../domain/manualControl';
import { MANUAL_RULES, SPEED_TABLE } from '../presentation/catalog';
import type { PadView } from '../presentation/types';
import { DialRenderer } from '../rendering/DialRenderer';
import { useEngine, useRenderer } from './EngineContext';
import './PadSheet.css';

function SpeedTable({ active }: { readonly active: PadView['activeRow'] }) {
  return (
    <table className="speedtbl">
      <thead>
        <tr><th>손동작</th><th>명령</th><th className="num">선속도 m/s</th><th className="num">각속도 rad/s</th></tr>
      </thead>
      <tbody>
        {SPEED_TABLE.map((row) => {
          const spec = COMMANDS[row.command];
          return (
            <tr key={row.command} className={row.command === active ? 'on' : undefined}>
              <td>{row.label}</td>
              <td className="mono small">{row.command}</td>
              <td className="num">{spec.linear.toFixed(2)}</td>
              <td className="num">{(spec.angular > 0 ? '+' : '') + spec.angular.toFixed(1)}</td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

export function PadSheet({ pad }: { readonly pad: PadView }) {
  const engine = useEngine();
  const renderer = useRenderer(DialRenderer);
  return (
    <Sheet
      title="수동 조종"
      meta="/cmd_vel · 20 Hz"
      tone={pad.tone}
      aside={<StatusBadge tone={pad.tone}>v {pad.linear.toFixed(2)} · ω {pad.angular.toFixed(2)}</StatusBadge>}
    >
      <div className="padgrid">
        <CanvasView renderer={renderer} scene={engine.dialScene} subscribe={engine.onFrame} label="현재 속도 방향" />
        <div className="cmdnow">
          <span className="k">지금 명령</span>
          <b>{pad.commandLabel}</b>
          <code className="k plain">{pad.commandCode}</code>
          <KeyValue className="mt8" label="마지막 조종 명령 후" value={`${pad.holdAge.toFixed(2)} s`} />
          <Bar kind="holdbar" fill={pad.holdRatio} marker title="0.5초 동안 새 명령이 없으면 멈춥니다" />
          <KeyValue className="mt4" label="0.5 s 넘으면 정지" value={pad.reaction} />
        </div>
      </div>
      <SpeedTable active={pad.activeRow} />
      <ul className="rulesl">
        {MANUAL_RULES.map((rule) => <li key={rule}>{rule}</li>)}
      </ul>
    </Sheet>
  );
}
