import { formatTime } from './time';
import type { NewThreadMessage, StoredChatTurn, ThreadMessage } from './types';

/**
 * 화면 대화에서 질문·답변만 뽑아 LLM 에 함께 보낼 글로 만든다 (Ollama 탭과 Claude Code 탭이 같은 대화를 이어서 보게).
 * 2026-11-29 사용자: Claude Code 탭에서 묻고 Ollama 탭으로 이어 물으면 Ollama 가 앞 대화를 몰랐다.
 */
export interface Turn {
  readonly who: 'user' | 'ollama' | 'claude';
  /** 질문이면 보낸 곳 */
  readonly to?: 'ollama' | 'claude';
  readonly text: string;
  readonly at?: string;
}

const MAX_TURN_CHARS = 1200;

export function turnsOf(messages: readonly ThreadMessage[]): Turn[] {
  const out: Turn[] = [];
  for (const m of messages) {
    if (m.kind === 'user') out.push({ who: 'user', to: m.to, text: m.text, at: m.at });
    else if (m.kind === 'ollama') out.push({ who: 'ollama', text: m.markdown, at: m.at });
    else if (m.kind === 'claude') out.push({ who: 'claude', text: m.reply.md, at: m.at });
  }
  return out;
}

/** 화면 대화 한 줄 → 저장할 줄. 질문·답변이 아니면 null */
export function toStoredTurn(m: ThreadMessage): StoredChatTurn | null {
  if (m.kind === 'user') return { who: 'user', to: m.to, text: m.text, at: m.at };
  if (m.kind === 'ollama') return { who: 'ollama', text: m.markdown, at: m.at, model: m.model, ms: Math.round(m.ms) };
  if (m.kind === 'claude') return { who: 'claude', text: m.reply.md, at: m.at, ms: Math.round(m.ms), session: m.reply.session };
  return null;
}

/** 저장된 줄 → 화면 대화. 다시 열었을 때 Claude 계획 승인 버튼은 다시 띄우지 않는다 */
export function fromStoredTurn(t: StoredChatTurn): NewThreadMessage {
  if (t.who === 'user') return { kind: 'user', to: t.to ?? 'ollama', text: t.text, at: t.at };
  if (t.who === 'ollama') return { kind: 'ollama', markdown: t.text, ms: t.ms ?? 0, model: t.model ?? 'Ollama', at: t.at };
  return { kind: 'claude', reply: { md: t.text, session: t.session }, ms: t.ms ?? 0, at: t.at };
}

/** Claude Code 가 아직 못 본 대화: 마지막 Claude 답 뒤의 것. 새 세션이면(전에 Claude 에 물은 적이 없으면) 전부. */
export function unseenByClaude(turns: readonly Turn[], hasSession: boolean): Turn[] {
  if (!hasSession) return [...turns];
  let last = -1;
  turns.forEach((t, i) => { if (t.who === 'claude') last = i; });
  return turns.slice(last + 1);
}

function label(t: Turn): string {
  const when = t.at ? ` (${formatTime(t.at)})` : '';
  if (t.who === 'user') return `[사람 질문 → ${t.to === 'claude' ? 'Claude Code' : 'Ollama'}]${when}`;
  return `[${t.who === 'claude' ? 'Claude Code' : 'Ollama'} 답]${when}`;
}

/** 오래된 것부터 적되, maxChars 를 넘으면 오래된 것부터 뺀다. 한 줄이 너무 길면 자른다. 없으면 빈 글. */
export function formatTurns(turns: readonly Turn[], maxChars: number): string {
  const blocks = turns.map((t) => {
    const body = t.text.length > MAX_TURN_CHARS ? `${t.text.slice(0, MAX_TURN_CHARS)} …(줄임)` : t.text;
    return `${label(t)}\n${body.trim()}`;
  });
  const kept: string[] = [];
  let size = 0;
  for (let i = blocks.length - 1; i >= 0; i -= 1) {
    if (size + blocks[i].length > maxChars && kept.length) break;
    kept.unshift(blocks[i]);
    size += blocks[i].length + 2;
  }
  const dropped = blocks.length - kept.length;
  return (dropped > 0 ? `(앞의 ${dropped}개는 길어서 뺌)\n\n` : '') + kept.join('\n\n');
}
