import type { AiServerClient } from '../api/AiServerClient';
import type { BridgeClient } from '../api/BridgeClient';
import type { ChatMessage, OllamaClient } from '../api/OllamaClient';
import { ANALYSIS_SCHEMA, APPROVAL_MESSAGE, STORED_CHAT_PROMPT, SYSTEM_PROMPT } from '../model/prompts';
import type { RunRecord } from '../model/RunRecord';
import type { AnalysisResult, ClaudeReply } from '../model/types';
import { TimedBackend, type AnalysisBackend, type Timed } from './AnalysisBackend';

const CONVERSATION_NOTE =
  '아래는 이 실행에 대해 지금까지 오간 대화다 (오래된 것부터). Claude Code 의 답은 다른 분석가의 의견이고, ' +
  '요약의 사람 메모(human_notes)가 가장 강한 근거다. 이 흐름을 이어서 마지막 질문에 답한다.';
const CLAUDE_CONTEXT_NOTE = '[참고: 이 세션 밖에서 이 실행에 대해 Ollama 와 오간 대화 (오래된 것부터)]';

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

  askOllama(run: RunRecord, question: string, context = ''): Promise<Timed<string>> {
    const history: ChatMessage[] = context
      ? [{ role: 'user', content: `${CONVERSATION_NOTE}\n\n${context}` }]
      : [];
    return this.timed(() => this.ollama.chat([...this.baseMessages(run), ...history, { role: 'user', content: question }]));
  }

  askClaude(run: RunRecord, question: string, context = ''): Promise<Timed<ClaudeReply>> {
    // Claude 는 자기 세션의 앞 대화는 기억한다. 못 본 Ollama 쪽 대화만 질문 앞에 붙인다
    const message = context ? `${CLAUDE_CONTEXT_NOTE}\n\n${context}\n\n[지금 질문]\n${question}` : question;
    // 저장된 실행은 이 PC 의 AI 서버가 Claude Code 를 부른다 (읽기 전용)
    if (run.isStored) return this.timed(() => this.aiServer.chat(run.data.dir, message, run.session));
    return this.timed(() => this.bridgeChat(run, message, false));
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
