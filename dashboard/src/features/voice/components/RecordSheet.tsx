import { Sheet, StatusBadge } from '../../../shared/ui';
import { useVoiceState } from './VoiceContext';

const TONE = { 응답: 'go', 안내만: 'wait', '확인 대기': 'manual', 적용: 'go', 취소: 'wait', 오류: 'fault' } as const;

export function RecordSheet() {
  const { log } = useVoiceState();
  return (
    <Sheet title="처리 로그">
      <div className="scroll">
        <table>
          <thead><tr><th>시각</th><th>입력</th><th>AI 해석</th><th>결과</th><th>해석 시간</th></tr></thead>
          <tbody>
            {log.length === 0 && <tr><td colSpan={5} className="muted">아직 처리한 말이 없습니다.</td></tr>}
            {[...log].reverse().map((e) => (
              <tr key={e.id}>
                <td className="mono">{e.time}</td>
                <td>“{e.said}”</td>
                <td><code>{e.intent}</code></td>
                <td><StatusBadge tone={TONE[e.result]}>{e.result}</StatusBadge></td>
                <td className="mono">{e.seconds != null ? `${e.seconds.toFixed(1)} s` : '—'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Sheet>
  );
}
