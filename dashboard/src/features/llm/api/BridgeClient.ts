import type { AnalysisResult, ClaudeReply, RunSummary } from '../model/types';
import { HttpClient } from './HttpClient';

export interface EscalatePayload {
  readonly run_dir: string;
  readonly summary: RunSummary;
  readonly ollama: AnalysisResult | null;
  readonly reason: string;
}

export interface BridgeChatPayload {
  readonly session_id: string | null;
  readonly run_dir: string;
  readonly message: string;
  readonly allow_edit: boolean;
}

/** PC 2 claude_bridge.py (Claude Code 를 claude -p 로 부르는 로컬 서버) */
export class BridgeClient extends HttpClient {
  constructor(host: () => string, private readonly timeoutMs: number, private readonly probeTimeoutMs: number) {
    super(host);
  }

  escalate(payload: EscalatePayload): Promise<ClaudeReply> {
    return this.postJson('/escalate', payload, this.timeoutMs);
  }

  chat(payload: BridgeChatPayload): Promise<ClaudeReply> {
    return this.postJson('/chat', payload, this.timeoutMs);
  }

  async health(): Promise<void> {
    await this.request('/health', {}, this.probeTimeoutMs);
  }
}
