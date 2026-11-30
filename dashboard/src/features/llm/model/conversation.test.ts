import { describe, expect, it } from 'vitest';
import { formatTurns, fromStoredTurn, toStoredTurn, turnsOf, unseenByClaude } from './conversation';
import type { ThreadMessage } from './types';

const reply = (md: string) => ({ md, session: 's1' }) as unknown as Extract<ThreadMessage, { kind: 'claude' }>['reply'];
const thread: ThreadMessage[] = [
  { kind: 'system', id: 1, text: '안내' },
  { kind: 'user', id: 2, to: 'claude', text: '왜 멈췄어?' },
  { kind: 'claude', id: 3, reply: reply('칸 위치가 -x 로 틀렸습니다'), ms: 1 },
  { kind: 'user', id: 4, to: 'ollama', text: '그럼 보정은?' },
  { kind: 'ollama', id: 5, markdown: '이미 넣은 칸 기준으로 맞춥니다', ms: 1, model: 'm' },
];

describe('conversation', () => {
  it('질문·답변만 뽑는다', () => {
    expect(turnsOf(thread).map((t) => t.who)).toEqual(['user', 'claude', 'user', 'ollama']);
  });
  it('Claude 는 마지막 Claude 답 뒤의 것만 못 봤다 (세션이 없으면 전부)', () => {
    const turns = turnsOf(thread);
    expect(unseenByClaude(turns, true).map((t) => t.text)).toEqual(['그럼 보정은?', '이미 넣은 칸 기준으로 맞춥니다']);
    expect(unseenByClaude(turns, false)).toHaveLength(4);
  });
  it('누가 누구에게 한 말인지 붙이고, 길면 오래된 것부터 뺀다', () => {
    const all = formatTurns(turnsOf(thread), 10_000);
    expect(all).toContain('[사람 질문 → Claude Code]');
    expect(all).toContain('[Claude Code 답]');
    expect(all.indexOf('왜 멈췄어?')).toBeLessThan(all.indexOf('그럼 보정은?'));
    const short = formatTurns(turnsOf(thread), 60);
    expect(short).toContain('뺌');
    expect(short).toContain('이미 넣은 칸 기준으로 맞춥니다');
    expect(short).not.toContain('왜 멈췄어?');
  });
  it('저장 줄로 바꿨다가 되돌려도 같은 대화 (승인 버튼은 다시 띄우지 않음)', () => {
    const saved = thread.map((m) => toStoredTurn({ ...m, at: '2026-11-29T13:00:00Z' })).filter((t) => t !== null);
    expect(saved.map((t) => t.who)).toEqual(['user', 'claude', 'user', 'ollama']);
    expect(saved[1].session).toBe('s1');
    const back = saved.map(fromStoredTurn);
    expect(back[1]).toMatchObject({ kind: 'claude', reply: { md: '칸 위치가 -x 로 틀렸습니다', session: 's1' } });
    expect(back[1]).not.toHaveProperty('decision');
    expect(back[3]).toMatchObject({ kind: 'ollama', model: 'm', at: '2026-11-29T13:00:00Z' });
  });
});
