import type { AiServerConfig } from '../../../config/env';
import { HttpClient } from '../../llm/api/HttpClient';
import type { Interpretation, Transcript } from '../domain/types';

export interface Interpreter {
  interpret(text: string): Promise<Interpretation>;
  transcribe(audio: Blob): Promise<Transcript>;
}

export interface Synthesis {
  /** 글을 읽은 소리 */
  synthesize(text: string): Promise<Blob>;
}

/** AI 서버(server/ai_server)의 음성 인식·말 해석·음성 합성. 아무것도 실행하지 않습니다. */
export class VoiceAiClient extends HttpClient implements Interpreter, Synthesis {
  constructor(private readonly config: Pick<AiServerConfig, 'host' | 'token' | 'chatTimeoutMs'>) {
    super(() => config.host);
  }

  interpret(text: string): Promise<Interpretation> {
    return this.postJson('/voice/interpret', { text }, this.config.chatTimeoutMs, this.auth());
  }

  async transcribe(audio: Blob): Promise<Transcript> {
    const response = await this.request('/voice/transcribe', {
      method: 'POST',
      headers: { ...this.auth(), 'Content-Type': audio.type || 'application/octet-stream' },
      body: audio,
    }, this.config.chatTimeoutMs);
    return (await response.json()) as Transcript;
  }

  async synthesize(text: string): Promise<Blob> {
    const response = await this.request('/voice/speak', {
      method: 'POST',
      headers: { ...this.auth(), 'Content-Type': 'application/json' },
      body: JSON.stringify({ text }),
    }, this.config.chatTimeoutMs);
    return response.blob();
  }

  private auth(): Record<string, string> {
    return { Authorization: `Bearer ${this.config.token}` };
  }
}
