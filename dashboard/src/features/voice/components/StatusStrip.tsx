import { ASSISTANT_NAME } from '../domain/labels';
import { useVoiceState } from './VoiceContext';

const TITLES = { idle: '입력 대기', interpreting: 'AI 해석 중', answering: '처리 중', applying: '적용 중' } as const;
const STEPS = [
  { title: '입력', detail: '글자 또는 음성(Whisper)' },
  { title: 'AI 해석', detail: 'Claude Code · 해석만' },
  { title: '응답 · 검사', detail: '메인 서버의 주문 값' },
  { title: '확인', detail: '순서 변경만' },
  { title: '적용', detail: '메인 서버' },
] as const;

export function StatusStrip() {
  const { phase, log, pending, sttSeconds, listening, speaking } = useVoiceState();
  const waiting = phase === 'idle' && pending !== null;
  const active = speaking && phase === 'idle' ? 0 : waiting ? 3 : { idle: -1, interpreting: 1, answering: 2, applying: 4 }[phase];
  const seconds = log[log.length - 1]?.seconds;
  return (
    <section className="ai-strip" aria-label="AI 대화 처리 상태">
      <div className={`ai-state ${phase === 'idle' && !waiting ? 't-go' : 't-manual'}`} aria-live="polite">
        <small>{ASSISTANT_NAME}</small>
        <b>{waiting ? '확인 대기' : phase === 'idle' && listening ? '듣는 중' : TITLES[phase]}</b>
        <small>정지는 바로, 시작·순서 변경은 승인 후 실행합니다.</small>
      </div>
      <ol className="ai-steps">
        {STEPS.map((s, i) => (
          <li key={s.title} className={active === i ? 'active' : i < active ? 'done' : undefined}>
            <i />
            <b>{s.title}</b>
            <small>{s.detail}</small>
          </li>
        ))}
      </ol>
      <div className="ai-latency">
        <small>마지막 시간 · 음성 변환 / AI 해석</small>
        <p><b>{sttSeconds != null ? `${sttSeconds.toFixed(1)} s` : '—'}</b> / <b>{seconds != null ? `${seconds.toFixed(1)} s` : '—'}</b></p>
      </div>
    </section>
  );
}
