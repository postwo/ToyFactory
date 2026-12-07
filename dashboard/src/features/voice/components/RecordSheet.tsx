import { Panel, Pill, type PillKind } from '../../../shared/ui/Panel';
import { useVoiceState } from './VoiceContext';

const KIND: Record<string, PillKind> = { 응답: 'ok', 안내만: 'wait', '확인 대기': 'wait', 적용: 'ok', 취소: 'idle', 오류: 'fail' };

export function RecordSheet() {
  const { log } = useVoiceState();
  return (
    <Panel title="처리 로그" className="ai-log">
      <ul className="ai-hist">
        {log.length === 0 && <li className="muted">아직 처리한 말이 없습니다.</li>}
        {[...log].reverse().map((e) => (
          <li key={e.id}>
            <span className="said">“{e.said}” → <code>{e.intent}</code></span>
            <span className="res">
              <Pill kind={KIND[e.result] ?? 'idle'}>{e.result}</Pill>
              <span className="mono muted">{e.seconds != null ? `${e.seconds.toFixed(1)} s` : '—'} · {e.time}</span>
            </span>
          </li>
        ))}
      </ul>
    </Panel>
  );
}
