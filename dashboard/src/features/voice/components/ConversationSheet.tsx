import { useEffect, useRef, useState, type FormEvent } from 'react';
import { Sheet } from '../../../shared/ui';
import { ASSISTANT_NAME } from '../domain/labels';
import { useVoice, useVoiceState } from './VoiceContext';

const WHO = { worker: '작업자', robot: ASSISTANT_NAME, error: '오류', ignored: '들림' } as const;

export function ConversationSheet() {
  const voice = useVoice();
  const { messages, phase, listening, speaking, pending, voiceOn, talking } = useVoiceState();
  const [text, setText] = useState('');
  const busy = phase !== 'idle';
  const thread = useRef<HTMLOListElement>(null);
  useEffect(() => {
    const el = thread.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [messages.length]);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (busy || !text.trim()) return;
    void voice.ask(text);
    setText('');
  };

  return (
    <Sheet title={`${ASSISTANT_NAME}과 대화`} meta="/voice/interpret">
      <ol className="ai-thread" ref={thread}>
        {messages.length === 0 && <li className="ai-event"><span /><span>아래에 입력하거나 예시를 누르세요.</span></li>}
        {messages.map((m) => (
          <li key={m.id}>
            <time>{m.time}</time>
            <div>
              <p className="ai-who"><b>{WHO[m.kind]}</b></p>
              <p className={`ai-text ai-${m.kind}`}>{m.text}</p>
            </div>
          </li>
        ))}
      </ol>
      <div className="ai-talk">
        <button className={listening ? `ai-mic on${speaking ? ' speaking' : ''}` : 'ai-mic'} type="button" aria-pressed={listening}
          aria-label={listening ? '대화 끝내기' : '대화 시작'} onClick={() => void voice.toggleListening()}>
          <svg width="26" height="26" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2">
            <rect x="9" y="3" width="6" height="12" rx="3" fill="currentColor" />
            <path d="M5 11a7 7 0 0 0 14 0M12 18v3" />
          </svg>
        </button>
        <div>
          <b>{talking ? `${ASSISTANT_NAME}이 말하는 중` : !listening ? '눌러서 대화 시작' : speaking ? '듣고 있어요…' : '듣는 중 · 다시 누르면 끕니다'}</b>
          <p className="muted">
            {voice.settings.requireName ? `"${ASSISTANT_NAME}, 수박 먼저 해줘"처럼 이름을 부르고 말하세요.` : '말하면 바로 처리합니다.'}
            {pending ? ` 지금은 "${voice.settings.yes[0]}" 또는 "${voice.settings.no[0]}"만 말해도 됩니다.` : ' 녹음은 저장하지 않습니다.'}
          </p>
        </div>
        <label className="ai-voice">
          <input type="checkbox" checked={voiceOn} onChange={(e) => voice.setVoice(e.target.checked)} />
          답 읽어 주기
        </label>
      </div>
      <form className="ai-input" onSubmit={submit}>
        <input value={text} onChange={(e) => setText(e.target.value)} maxLength={voice.settings.maxChars} placeholder="예: 지금 몇 번째 과일이야?" aria-label={`${ASSISTANT_NAME}에게 물어보기`} />
        <button className="btn primary" type="submit" disabled={busy || !text.trim()}>보내기</button>
      </form>
      <div className="ai-examples">
        {voice.settings.examples.map((e) => <button key={e} className="btn" type="button" disabled={busy} onClick={() => void voice.ask(e)}>{e}</button>)}
      </div>
    </Sheet>
  );
}
