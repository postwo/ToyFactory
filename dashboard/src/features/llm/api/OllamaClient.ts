import type { OllamaConfig } from '../../../config/env';
import { HttpClient } from './HttpClient';

export interface ChatMessage {
  readonly role: 'system' | 'user' | 'assistant';
  readonly content: string;
}

interface ChatResponse {
  readonly message?: { readonly content?: string };
}

interface TagsResponse {
  readonly models?: ReadonlyArray<{ readonly name?: string }>;
}

export interface OllamaTarget {
  readonly host: string;
  readonly model: string;
}

/** PC 1 Ollama /api/chat, /api/tags */
export class OllamaClient extends HttpClient {
  constructor(
    private readonly target: () => OllamaTarget,
    private readonly config: Pick<OllamaConfig, 'numCtx' | 'timeoutMs' | 'retries'>,
    private readonly probeTimeoutMs: number,
  ) {
    super(() => target().host);
  }

  get numCtx(): number {
    return this.config.numCtx;
  }

  /** schema 를 주면 그 JSON 스키마로 응답을 강제합니다. 실패하면 retries 번까지 다시 시도합니다. */
  async chat(messages: readonly ChatMessage[], schema?: object): Promise<string> {
    const body = {
      model: this.target().model,
      messages,
      stream: false,
      // qwen3.5 등 생각(thinking) 모델은 기본으로 길게 생각해서 시간 제한(60 s)을 넘긴다. AI 서버와 같이 끈다.
      think: false,
      options: { temperature: 0, num_ctx: this.config.numCtx },
      ...(schema ? { format: schema } : {}),
    };
    let lastError: unknown;
    for (let attempt = 0; attempt < this.config.retries; attempt++) {
      try {
        const response = await this.postJson<ChatResponse>('/api/chat', body, this.config.timeoutMs);
        return response.message?.content ?? '';
      } catch (error) {
        lastError = error;
      }
    }
    throw lastError;
  }

  /** 이 Ollama 에 받아 둔 모델 이름 목록 */
  async listModels(): Promise<string[]> {
    const response = await this.getJson<TagsResponse>('/api/tags', this.probeTimeoutMs);
    return (response.models ?? []).map((m) => m.name ?? '').filter(Boolean);
  }

  /** 지금 설정한 모델 이름 */
  get model(): string {
    return this.target().model;
  }
}
