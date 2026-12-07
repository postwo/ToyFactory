import { Panel, Pill } from '../../../shared/ui/Panel';
import { ASSISTANT_NAME } from '../domain/labels';
import { useVoice, useVoiceState } from './VoiceContext';
import { FruitRow } from './FruitRow';

/** 바뀔 내용을 보여 주고 승인·취소를 받습니다. */
export function PendingSheet() {
  const voice = useVoice();
  const { pending, phase } = useVoiceState();
  const busy = phase !== 'idle';
  const total = Math.max(1, voice.settings.confirmSeconds);
  return (
    <Panel title={pending ? '⚑ 확인 대기' : '확인 대기'} aside={pending ? <Pill kind="wait">적용 전</Pill> : undefined}
      className={pending ? 'ai-pending waiting' : 'ai-pending'}>
      {!pending ? (
        <div className="ai-empty">
          <b>확인 대기 중인 요청 없음</b>
          <span>순서 변경이나 시작·재개를 말하면, 실행하기 전에 여기에서 먼저 확인합니다.</span>
        </div>
      ) : (
        <div className="ai-change">
          {pending.type === 'reorder' ? (
            <>
              <b className="q">조립 순서를 바꿀까요?</b>
              <FruitRow label="전" fruits={pending.proposal.base} />
              <FruitRow label="후" fruits={pending.proposal.fruits} mark={(i) => (pending.proposal.base[i] !== pending.proposal.fruits[i] ? 'changed' : undefined)} />
              {pending.proposal.fixedCount > 0 && <p className="muted">앞의 {pending.proposal.fixedCount}개는 이미 조립했거나 작업 중이라 그대로입니다.</p>}
            </>
          ) : (
            <>
              <b className="q">작업을 {pending.command === 'START' ? '시작' : '재개'}할까요?</b>
              <p>승인하면 로봇이 움직입니다. 작업 영역을 확인하세요.</p>
            </>
          )}
          <div className="ai-cd">
            <span className="ai-count" role="timer" aria-label="남은 시간(초)">{pending.secondsLeft}</span>
            <span className="bar"><i style={{ width: `${Math.min(100, (pending.secondsLeft / total) * 100)}%` }} /></span>
          </div>
          <p className="muted">{pending.type === 'command' && voice.settings.motionNeedsName ? `말로는 "${ASSISTANT_NAME}, ${voice.settings.yes[0]}"` : `"${voice.settings.yes[0]}"라고 답해도 됩니다`} · 답이 없으면 실행하지 않습니다.</p>
          <div className="ai-actions">
            <button className="btn primary" type="button" disabled={busy} onClick={() => void voice.confirm()}>승인</button>
            <button className="btn" type="button" disabled={busy} onClick={() => voice.cancel()}>취소</button>
          </div>
        </div>
      )}
    </Panel>
  );
}
