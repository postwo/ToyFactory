import type { AiServerConfig } from '../../../config/env';
import type { ClaudeReply, StoredChatTurn, StoredRunDetail, StoredRunItem } from '../model/types';
import { HttpClient } from './HttpClient';

export interface AiServerHealth {
  readonly ollama_connected?: boolean;
  readonly ollama_model?: string;
  /** 이 PC 에서 claude 명령을 쓸 수 있고 설정에서 켜져 있는가 */
  readonly claude_code_available?: boolean;
}

/** 이 PC 의 AI 서버(server/ai_server)에 저장된 실행: 분석 결과, 프롬프트, 상태, 증거 사진. */
export class AiServerClient extends HttpClient {
  constructor(
    host: () => string,
    private readonly config: Pick<AiServerConfig, 'token' | 'timeoutMs' | 'chatTimeoutMs'>,
    private readonly probeTimeoutMs: number,
  ) {
    super(host);
  }

  get hasToken(): boolean {
    return this.config.token.length > 0;
  }

  async listRuns(): Promise<readonly StoredRunItem[]> {
    const body = await this.authorizedJson<{ readonly runs: readonly StoredRunItem[] }>('/runs', this.config.timeoutMs);
    return body.runs;
  }

  getRun(name: string): Promise<StoredRunDetail> {
    return this.authorizedJson(`/runs/${encodeURIComponent(name)}`, this.config.timeoutMs);
  }

  /**
   * 증거 사진 (GET /runs/<실행>/evidence/<사진>). <img> 는 인증 헤더를 못 붙이므로 토큰을 붙여 받아
   * 브라우저 안 주소(blob:)로 돌려준다. 다 쓰면 URL.revokeObjectURL 로 놓아 준다.
   */
  async evidenceImageUrl(run: string, file: string): Promise<string> {
    const response = await this.request(`/runs/${encodeURIComponent(run)}/evidence/${encodeURIComponent(file)}`,
      { headers: { Authorization: `Bearer ${this.config.token}` } }, this.config.timeoutMs);
    return URL.createObjectURL(await response.blob());
  }

  /**
   * 다시 분석 (POST /runs/<실행>/analyze). 백그라운드로 돌고 바로 돌아온다. 진행은 getRun 의 state 로 본다.
   * claude=false: 평소 규칙 (Ollama → 넘김 조건이면 Claude Code). claude=true: Ollama 를 건너뛰고 Claude Code 로.
   * 이미 분석 중이면 409.
   */
  async analyzeRun(run: string, claude: boolean): Promise<{ readonly state: string }> {
    const response = await this.request(`/runs/${encodeURIComponent(run)}/analyze`, {
      method: 'POST',
      headers: { Authorization: `Bearer ${this.config.token}`, 'Content-Type': 'application/json' },
      body: JSON.stringify({ claude }),
    }, this.config.timeoutMs);
    return (await response.json()) as { readonly state: string };
  }

  /**
   * 사람 메모 남기기 (POST /runs/<실행>/notes). 비상정지 이유는 kind 'estop_reason'.
   * AI 서버가 실행 로그에 남기고 프롬프트를 다시 만든다 (이미 분석했으면 상태가 '다시 분석 필요').
   */
  async addNote(run: string, text: string, kind: 'estop_reason' | 'note', item?: string | null): Promise<void> {
    await this.request(`/runs/${encodeURIComponent(run)}/notes`, {
      method: 'POST',
      headers: { Authorization: `Bearer ${this.config.token}`, 'Content-Type': 'application/json' },
      body: JSON.stringify({ text, kind, item: item ?? null }),
    }, this.config.chatTimeoutMs);
  }

  /** 대화 한 줄을 실행 폴더에 남긴다 (POST /runs/<실행>/chat → results/chat.jsonl) */
  async saveChat(run: string, turn: StoredChatTurn): Promise<void> {
    await this.request(`/runs/${encodeURIComponent(run)}/chat`, {
      method: 'POST',
      headers: { Authorization: `Bearer ${this.config.token}`, 'Content-Type': 'application/json' },
      body: JSON.stringify(turn),
    }, this.config.chatTimeoutMs);
  }

  /** 저장된 실행에 대해 Claude Code 에 질문 (읽기 전용, POST /chat). session_id 가 있으면 대화를 이어간다. */
  async chat(run: string, message: string, sessionId: string | null): Promise<ClaudeReply> {
    const response = await this.request('/chat', {
      method: 'POST',
      headers: { Authorization: `Bearer ${this.config.token}`, 'Content-Type': 'application/json' },
      body: JSON.stringify({ run, message, session_id: sessionId }),
    }, this.config.chatTimeoutMs);
    return (await response.json()) as ClaudeReply;
  }

  /** 토큰 없이 부를 수 있다. Claude Code 사용 가능 여부도 여기서 본다. */
  health(): Promise<AiServerHealth> {
    return this.getJson('/health', this.probeTimeoutMs);
  }

  private async authorizedJson<T>(path: string, timeoutMs: number): Promise<T> {
    const response = await this.request(path, { headers: { Authorization: `Bearer ${this.config.token}` } }, timeoutMs);
    return (await response.json()) as T;
  }
}
