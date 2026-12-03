import { useEffect, useRef, useState, type KeyboardEvent } from 'react';
import { Panel } from '../../../shared/ui';
import type { Route } from '../model/types';
import { useLlm, useLlmState } from './LlmContext';
import { ThreadList } from './ThreadMessages';

const ROUTES: ReadonlyArray<{ readonly id: Route; readonly label: string }> = [
  { id: 'auto', label: '자동 (Ollama → 실패 시 Claude Code)' },
  { id: 'ollama', label: 'Ollama' },
  { id: 'claude', label: 'Claude Code' },
];

function Composer({ stored }: { readonly stored: boolean }) {
  const llm = useLlm();
  const { route } = useLlmState();
  const [text, setText] = useState('');

  const submit = () => {
    if (!text.trim()) return;
    void llm.send(text);
    setText('');
  };
  const onKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) submit();
  };

  return (
    <div className="composer">
      <div className="comprow">
        <div className="seg" role="group" aria-label="보낼 곳">
          {ROUTES.map((r) => (
            <button key={r.id} type="button" aria-pressed={route === r.id} onClick={() => llm.setRoute(r.id)}>{r.label}</button>
          ))}
        </div>
        <button className="btn sm" type="button" onClick={() => void llm.analyze()}>이 실행 다시 분석</button>
      </div>
      <div className="comp-input">
        <textarea id="llm-msg" aria-label="질문" value={text} onChange={(e) => setText(e.target.value)} onKeyDown={onKeyDown}
          placeholder="예: 라인 실패율이 오른 구간의 조도 값도 같이 봐줘  (Ctrl+Enter 로 보내기)" />
        <button className="btn primary" type="button" disabled={!text.trim()} onClick={submit}>보내기</button>
      </div>
      <span className="composer-note">
        {stored
          ? 'LLM은 로봇에 명령하지 않습니다. Claude Code는 읽기 전용이라 코드를 고치지 않고, 수정 요청에는 계획만 답합니다.'
          : 'LLM은 로봇에 명령하지 않습니다. 코드 수정은 Claude Code가 계획을 보여주고 승인한 뒤에만 합니다.'}
      </span>
    </div>
  );
}

/** 선택한 실행의 원인 분석 대화 */
export function ChatSheet() {
  const llm = useLlm();
  const { runs, current, threads, rules } = useLlmState();
  const messages = threads[current] ?? [];
  const run = runs[current];
  const threadRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const el = threadRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [messages]);

  return (
    <Panel
      title="원인 분석"
      note={run?.title.replace(' · ', ' ')}
      aside={<div className="chips">{rules.map((rule) => <span key={rule} className="chip">{rule}</span>)}</div>}
      className="chatsheet"
      padded={false}
    >
      <div className="thread" ref={threadRef} aria-live="polite">
        {run && (
          <details className="json-box">
            <summary>로그 요약 · analysis.json summary (두 LLM 공통 입력)</summary>
            <pre className="json">{run.summaryJson}</pre>
          </details>
        )}
        <ThreadList messages={messages} onDecide={(id, approve) => void llm.decide(id, approve)} />
      </div>
      <Composer stored={run?.stored ?? false} />
    </Panel>
  );
}
