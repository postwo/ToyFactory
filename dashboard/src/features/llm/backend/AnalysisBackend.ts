import type { RunRecord } from '../model/RunRecord';
import type { AnalysisResult, ClaudeReply } from '../model/types';

export interface Timed<T> {
  readonly value: T;
  readonly ms: number;
}

/** 원인 분석을 실제로 수행하는 쪽. 시연(저장된 응답)과 실제 연결이 같은 모양을 따릅니다. */
export interface AnalysisBackend {
  analyze(run: RunRecord): Promise<Timed<AnalysisResult>>;
  escalate(run: RunRecord, result: AnalysisResult | null, reason: string): Promise<Timed<ClaudeReply>>;
  /** context: 앞서 이 실행에 대해 오간 대화 (Ollama·Claude Code 공통, model/conversation.ts). 없으면 빈 글 */
  askOllama(run: RunRecord, question: string, context?: string): Promise<Timed<string>>;
  /** context: Claude Code 가 아직 못 본 대화 (Ollama 와 오간 것). 없으면 빈 글 */
  askClaude(run: RunRecord, question: string, context?: string): Promise<Timed<ClaudeReply>>;
  approvePlan(run: RunRecord): Promise<Timed<ClaudeReply>>;
}

export abstract class TimedBackend {
  protected async timed<T>(work: () => Promise<T>): Promise<Timed<T>> {
    const start = performance.now();
    const value = await work();
    return { value, ms: performance.now() - start };
  }
}
