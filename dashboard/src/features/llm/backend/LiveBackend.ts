import type { AiServerClient } from '../api/AiServerClient';
import type { BridgeClient } from '../api/BridgeClient';
import type { ChatMessage, OllamaClient } from '../api/OllamaClient';
import { ANALYSIS_SCHEMA, APPROVAL_MESSAGE, STORED_CHAT_PROMPT, SYSTEM_PROMPT } from '../model/prompts';
import type { RunRecord } from '../model/RunRecord';
import type { AnalysisResult, ClaudeReply } from '../model/types';
import { TimedBackend, type AnalysisBackend, type Timed } from './AnalysisBackend';

/** 실제 Ollama 와 Claude Code 브리지에 요청합니다. */
export class LiveBackend extends TimedBackend implements AnalysisBackend {
  constructor(private readonly ollama: OllamaClient, private readonly bridge: BridgeClient, private readonly aiServer: AiServerClient) {
    super();
  }

  analyze(run: RunRecord): Promise<Timed<AnalysisResult>> {
    return this.timed(async () => JSON.parse(await this.ollama.chat(this.baseMessages(run), ANALYSIS_SCHEMA)) as AnalysisResult);
  }

  escalate(run: RunRecord, result: AnalysisResult | null, reason: string): Promise<Timed<ClaudeReply>> {
    return this.timed(() => this.bridge.escalate({ run_dir: run.runDir, summary: run.summary, ollama: result, reason }));
  }

  askOllama(run: RunRecord, question: string): Promise<Timed<string>> {
    return this.timed(() => this.ollama.chat([...this.baseMessages(run), { role: 'user', content: question }]));
  }

  askClaude(run: RunRecord, question: string): Promise<Timed<ClaudeReply>> {
    // 저장된 실행은 이 PC 의 AI 서버가 Claude Code 를 부른다 (읽기 전용)
    if (run.isStored) return this.timed(() => this.aiServer.chat(run.data.dir, question, run.session));
    return this.timed(() => this.bridgeChat(run, question, false));
  }

  approvePlan(run: RunRecord): Promise<Timed<ClaudeReply>> {
    return this.timed(() => this.bridgeChat(run, APPROVAL_MESSAGE, true));
  }

  private bridgeChat(run: RunRecord, message: string, allowEdit: boolean): Promise<ClaudeReply> {
    return this.bridge.chat({ session_id: run.session, run_dir: run.runDir, message, allow_edit: allowEdit });
  }

  private baseMessages(run: RunRecord): ChatMessage[] {
    const stored = run.data.stored;
    if (stored) {
      return [
        { role: 'system', content: STORED_CHAT_PROMPT },
        { role: 'user', content: JSON.stringify({ summary: stored.summary, analysis: stored.analysis }) },
      ];
    }
    return [
      { role: 'system', content: SYSTEM_PROMPT },
      { role: 'user', content: run.summaryText },
    ];
  }
}
