import type { AiServerConfig } from '../../../config/env';
import type { StoredRunDetail, StoredRunItem } from '../model/types';
import { HttpClient } from './HttpClient';

export interface AiServerHealth {
  readonly ollama_connected?: boolean;
  readonly ollama_model?: string;
  /** 이 PC 에서 claude 명령을 쓸 수 있고 설정에서 켜져 있는가 */
  readonly claude_code_available?: boolean;
}

/** 이 PC 의 AI 서버(server/ai_server)에 저장된 분석 결과. 읽기만 합니다. */
export class AiServerClient extends HttpClient {
  constructor(host: () => string, private readonly config: Pick<AiServerConfig, 'token' | 'timeoutMs'>, private readonly probeTimeoutMs: number) {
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

  /** 토큰 없이 부를 수 있다. Claude Code 사용 가능 여부도 여기서 본다. */
  health(): Promise<AiServerHealth> {
    return this.getJson('/health', this.probeTimeoutMs);
  }

  private async authorizedJson<T>(path: string, timeoutMs: number): Promise<T> {
    const response = await this.request(path, { headers: { Authorization: `Bearer ${this.config.token}` } }, timeoutMs);
    return (await response.json()) as T;
  }
}
