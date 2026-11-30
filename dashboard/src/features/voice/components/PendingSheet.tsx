import { Sheet } from '../../../shared/ui';
import { useVoice, useVoiceState } from './VoiceContext';
import { FruitRow } from './FruitRow';

/** 바뀌기 전과 후를 보여 주고 승인·취소를 받습니다. */
export function PendingSheet() {
  const voice = useVoice();
  const { pending, phase } = useVoiceState();
  const busy = phase !== 'idle';
  return (
    <Sheet title="확인 대기" meta={pending ? '적용 전' : undefined} className={pending ? 'ai-pending waiting' : 'ai-pending'}>
      {!pending ? (
        <p className="muted">순서를 바꿔 달라고 말하면, 적용하기 전에 여기에 바뀌기 전과 후를 먼저 보여 줍니다.</p>
      ) : (
        <div className="ai-change">
          <b>꽂는 순서를 바꿀까요?</b>
          <FruitRow label="전" fruits={pending.proposal.base} />
          <FruitRow label="후" fruits={pending.proposal.fruits} mark={(i) => (pending.proposal.base[i] !== pending.proposal.fruits[i] ? 'changed' : undefined)} />
          {pending.proposal.fixedCount > 0 && <p className="muted">앞의 {pending.proposal.fixedCount}개는 이미 꽂았거나 작업 중이라 그대로입니다.</p>}
          <div className="ai-actions">
            <button className="btn ai-approve t-go" type="button" disabled={busy} onClick={() => void voice.confirm()}>승인</button>
            <button className="btn" type="button" disabled={busy} onClick={() => voice.cancel()}>취소</button>
            <span className="muted">"{voice.settings.yes[0]}"라고 입력해도 됩니다. 답이 없으면 바꾸지 않습니다.</span>
            <span className="ai-count" role="timer" aria-label="남은 시간(초)">{pending.secondsLeft}</span>
          </div>
        </div>
      )}
    </Sheet>
  );
}
