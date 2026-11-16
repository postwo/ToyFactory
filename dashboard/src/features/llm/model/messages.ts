import type { AnalysisResult, ClaudeReply, NewThreadMessage, Validation } from './types';

/** 대화 스레드에 반복해서 쓰는 메시지 모양을 한곳에서 만듭니다. */
export const Messages = {
  summarySent(bytes: number, model: string, numCtx: number): NewThreadMessage {
    return { kind: 'system', text: `summary.json ${(bytes / 1024).toFixed(1)} KB 전송 → ${model} · num_ctx ${numCtx} · temperature 0 · JSON 스키마 강제` };
  },
  analysis(result: AnalysisResult, validation: Validation, ms: number, model: string): NewThreadMessage {
    return { kind: 'analysis', result, validation, ms, model };
  },
  noEscalation(): NewThreadMessage {
    return { kind: 'system', text: '넘김 조건 없음 · Claude Code를 부르지 않습니다' };
  },
  escalated(reason: string): NewThreadMessage {
    return { kind: 'notice', tone: 'manual', title: 'Claude Code로 넘김', text: `${reason} · escalate.sh → claude -p (읽기 도구만, API 키 제거)` };
  },
  escalationCapped(limit: number): NewThreadMessage {
    return { kind: 'notice', tone: 'wait', title: '넘김 보류', text: `오늘 최대 횟수(${limit}회)에 닿았습니다. Ollama 리포트만 남깁니다.` };
  },
  claude(reply: ClaudeReply, ms: number): NewThreadMessage {
    return { kind: 'claude', reply, ms, decision: reply.plan ? 'pending' : undefined };
  },
  failure(title: string, text: string): NewThreadMessage {
    return { kind: 'notice', tone: 'fault', title, text };
  },
  typing(who: string): NewThreadMessage {
    return { kind: 'typing', who };
  },
} as const;
