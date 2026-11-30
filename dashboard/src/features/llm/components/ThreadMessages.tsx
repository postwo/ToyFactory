import type { ReactNode } from 'react';
import { cx } from '../../../shared/lib/classNames';
import { Bar, KeyValue, Markdown, StatusBadge, toneClass, type Tone } from '../../../shared/ui';
import { formatTime } from '../model/time';
import type { RootCause, ThreadMessage } from '../model/types';
import { FixCard, StoredRunCards } from './StoredRunCards';
import './ThreadMessages.css';

type Avatar = 'ollama' | 'claude';
const AVATAR_LABEL: Readonly<Record<Avatar, string>> = { ollama: 'OL', claude: 'CC' };
const CONFIDENCE_MARK = 0.6;

const seconds = (ms: number) => `${(ms / 1000).toFixed(1)} s`;
/** 카드 오른쪽 위 설명 끝에 시각을 붙인다 */
const withTime = (meta: string, at?: string) => (at ? `${meta} · ${formatTime(at)}` : meta);

interface CardProps {
  readonly avatar: Avatar;
  readonly title: string;
  readonly meta: string;
  readonly tone?: Tone;
  readonly children: ReactNode;
}

/** LLM 응답 카드 공통 틀 */
function Card({ avatar, title, meta, tone, children }: CardProps) {
  return (
    <div className={cx('card', tone && toneClass(tone))}>
      <div className="card-h">
        <b><span className={cx('who-ic', avatar)}>{AVATAR_LABEL[avatar]}</span>{title}</b>
        <span className="k">{meta}</span>
      </div>
      <div className="card-b">{children}</div>
    </div>
  );
}

function CauseLine({ cause }: { readonly cause: RootCause }) {
  const tone: Tone = cause.code === 'UNKNOWN' || cause.confidence < CONFIDENCE_MARK ? 'wait' : 'go';
  return (
    <div className={cx('cause-line', toneClass(tone), cause.rank > 1 && 'r2')}>
      <span className="mono muted">{cause.rank}</span>
      <div>
        <code>{cause.code}</code>
        <div className="cause-desc">{cause.description}</div>
        <div className="chips mt4">{cause.evidence.map((e) => <span key={e} className="chip">근거 #{e}</span>)}</div>
      </div>
      <div>
        <KeyValue label="확신도" value={cause.confidence.toFixed(2)} />
        <Bar kind="cbar" className="mt4" fill={cause.confidence} marker={CONFIDENCE_MARK} />
      </div>
    </div>
  );
}

type Of<K extends ThreadMessage['kind']> = Extract<ThreadMessage, { kind: K }>;

function AnalysisCard({ message }: { readonly message: Of<'analysis'> }) {
  const { result, validation } = message;
  return (
    <Card avatar="ollama" tone="wait" title="Ollama 1차 분석" meta={withTime(`${message.model} · ${seconds(message.ms)} · analysis.json`, message.at)}>
      <p><b>현상</b> {result.phenomenon}</p>
      {result.root_causes.map((c) => <CauseLine key={c.rank} cause={c} />)}
      <p><b>확인 방법</b> {result.how_to_verify}</p>
      <div><b>권장 조치</b><ul>{result.actions.map((a) => <li key={a}>{a}</li>)}</ul></div>
      <div className="verdict-line">
        <StatusBadge tone={validation.ok ? 'go' : 'fault'} icon={validation.ok ? 'check' : 'cross'}>
          {validation.ok ? '근거 검증 통과' : validation.why}
        </StatusBadge>
        <span className="muted">판정은 바뀌지 않습니다</span>
      </div>
    </Card>
  );
}

function ClaudeCard({ message, onDecide }: { readonly message: Of<'claude'>; readonly onDecide: (id: number, approve: boolean) => void }) {
  const { reply, decision } = message;
  return (
    <Card avatar="claude" title="Claude Code 2차 진단" meta={withTime(`읽기 전용 · session ${reply.session ?? '—'} · ${seconds(message.ms)}`, message.at)}>
      <Markdown source={reply.md} />
      {decision && (
        <div className="approve">
          <span className="approve-hint">이 계획대로 고칠까요? 승인 전에는 코드를 바꾸지 않습니다.</span>
          <button className="btn primary" type="button" disabled={decision !== 'pending'} onClick={() => onDecide(message.id, true)}>계획 승인</button>
          <button className="btn" type="button" disabled={decision !== 'pending'} onClick={() => onDecide(message.id, false)}>거절</button>
        </div>
      )}
    </Card>
  );
}

function ThreadItem({ message, onDecide }: { readonly message: ThreadMessage; readonly onDecide: (id: number, approve: boolean) => void }) {
  switch (message.kind) {
    case 'system':
      return <div className="msg-sys">{message.text}</div>;
    case 'user':
      return (
        <div className="msg-user">
          <span className="k">→ {message.to === 'claude' ? 'Claude Code' : 'Ollama'}{message.at ? ` · ${formatTime(message.at)}` : ''}</span>
          {message.text}
        </div>
      );
    case 'typing':
      return <div className="typing">{message.who} 응답 기다리는 중<i /><i /><i /></div>;
    case 'analysis':
      return <AnalysisCard message={message} />;
    case 'ollama':
      return (
        <Card avatar="ollama" title="Ollama" meta={withTime(`${message.model} · ${seconds(message.ms)}`, message.at)}>
          <Markdown source={message.markdown} />
        </Card>
      );
    case 'claude':
      return <ClaudeCard message={message} onDecide={onDecide} />;
    case 'stored':
      return <StoredRunCards detail={message.detail} />;
    case 'fix':
      return <FixCard markdown={message.markdown} />;
    case 'notice':
      return <div className={cx('esc', toneClass(message.tone))}><b>{message.title}</b><span>{message.text}</span></div>;
  }
}

interface ThreadListProps {
  readonly messages: readonly ThreadMessage[];
  readonly onDecide: (id: number, approve: boolean) => void;
}

export function ThreadList({ messages, onDecide }: ThreadListProps) {
  if (!messages.length) return <div className="msg-sys">보여 줄 분석이 없습니다. 시연 모드에서는 “이 실행 다시 분석”을, 아니면 “결과 새로 읽기”를 누르세요.</div>;
  return <>{messages.map((m) => <ThreadItem key={m.id} message={m} onDecide={onDecide} />)}</>;
}
