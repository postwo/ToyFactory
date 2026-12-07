import { HttpClient } from '../../llm/api/HttpClient';

export interface EstopResult {
  readonly estop: boolean;
}

/** 비상 정지에 필요한 메인 서버 기능 */
export interface SafetyServer {
  emergencyStop(): Promise<EstopResult>;
  reset(): Promise<EstopResult>;
  status(): Promise<EstopResult>;
}

/**
 * 메인 서버(ros/src/glr_main_server)의 비상 정지 API.
 * 서버에 CORS 설정이 없어 Vite 프록시를 거칩니다(vite.config.ts).
 */
export class MainServerClient extends HttpClient implements SafetyServer {
  constructor(basePath: string, private readonly timeoutMs: number) {
    super(() => basePath);
  }

  emergencyStop(): Promise<EstopResult> {
    return this.post('/emergency_stop');
  }

  reset(): Promise<EstopResult> {
    return this.post('/reset');
  }

  async status(): Promise<EstopResult> {
    return MainServerClient.check(await this.getJson<unknown>('/status', this.timeoutMs));
  }

  /** GET /orders: 형식 확인은 쓰는 쪽(domain/sequence)이 합니다. */
  orders(): Promise<unknown> {
    return this.getJson<unknown>('/orders', this.timeoutMs);
  }

  private async post(path: string): Promise<EstopResult> {
    return MainServerClient.check(await this.postJson<unknown>(path, {}, this.timeoutMs));
  }

  /** 프록시가 없으면 HTML 이 올 수 있으므로, 성공으로 보기 전에 형식을 확인합니다. */
  private static check(body: unknown): EstopResult {
    const estop = (body as { estop?: unknown } | null)?.estop;
    if (typeof estop !== 'boolean') throw new SyntaxError('estop 값이 없습니다');
    return { estop };
  }
}
