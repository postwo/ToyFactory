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
  readonly models?: readonly unknown[];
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

  async countModels(): Promise<number> {
    const response = await this.getJson<TagsResponse>('/api/tags', this.probeTimeoutMs);
    return (response.models ?? []).length;
  }
}
