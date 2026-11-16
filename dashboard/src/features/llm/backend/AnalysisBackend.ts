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
  askOllama(run: RunRecord, question: string): Promise<Timed<string>>;
  askClaude(run: RunRecord, question: string): Promise<Timed<ClaudeReply>>;
  approvePlan(run: RunRecord): Promise<Timed<ClaudeReply>>;
}

export abstract class TimedBackend {
  protected async timed<T>(work: () => Promise<T>): Promise<Timed<T>> {
    const start = performance.now();
    const value = await work();
    return { value, ms: performance.now() - start };
  }
}
