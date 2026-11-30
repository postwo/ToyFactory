import { Sheet } from '../../../shared/ui';
import { ASSISTANT_NAME } from '../domain/labels';
import { useVoice, useVoiceState } from './VoiceContext';
import { FruitRow } from './FruitRow';

/** 바뀔 내용을 보여 주고 승인·취소를 받습니다. */
export function PendingSheet() {
  const voice = useVoice();
  const { pending, phase } = useVoiceState();
  const busy = phase !== 'idle';
  return (
    <Sheet title="확인 대기" meta={pending ? '적용 전' : undefined} className={pending ? 'ai-pending waiting' : 'ai-pending'}>
      {!pending ? (
        <p className="muted">순서 변경이나 시작·재개를 말하면, 실행하기 전에 여기에서 먼저 확인합니다.</p>
      ) : (
        <div className="ai-change">
          {pending.type === 'reorder' ? (
            <>
              <b>꽂는 순서를 바꿀까요?</b>
              <FruitRow label="전" fruits={pending.proposal.base} />
              <FruitRow label="후" fruits={pending.proposal.fruits} mark={(i) => (pending.proposal.base[i] !== pending.proposal.fruits[i] ? 'changed' : undefined)} />
              {pending.proposal.fixedCount > 0 && <p className="muted">앞의 {pending.proposal.fixedCount}개는 이미 꽂았거나 작업 중이라 그대로입니다.</p>}
            </>
          ) : (
            <>
              <b>작업을 {pending.command === 'START' ? '시작' : '재개'}할까요?</b>
              <p>승인하면 로봇이 움직입니다. 작업 영역을 확인하세요.</p>
            </>
          )}
          <div className="ai-actions">
            <button className="btn ai-approve t-go" type="button" disabled={busy} onClick={() => void voice.confirm()}>승인</button>
            <button className="btn" type="button" disabled={busy} onClick={() => voice.cancel()}>취소</button>
            <span className="muted">{pending.type === 'command' && voice.settings.motionNeedsName ? `말로는 "${ASSISTANT_NAME}, ${voice.settings.yes[0]}"` : `"${voice.settings.yes[0]}"라고 답해도 됩니다`} · 답이 없으면 실행하지 않습니다.</span>
            <span className="ai-count" role="timer" aria-label="남은 시간(초)">{pending.secondsLeft}</span>
          </div>
        </div>
      )}
    </Sheet>
  );
}
