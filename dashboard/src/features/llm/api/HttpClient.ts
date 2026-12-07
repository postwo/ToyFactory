/** 시간 제한이 있는 JSON HTTP 클라이언트의 기반 클래스. 주소는 호출할 때마다 다시 읽습니다. */
export abstract class HttpClient {
  protected constructor(private readonly baseUrl: () => string) {}

  protected url(path: string): string {
    return this.baseUrl().replace(/\/$/, '') + path;
  }

  protected async request(path: string, init: RequestInit, timeoutMs: number): Promise<Response> {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeoutMs);
    try {
      const response = await fetch(this.url(path), { ...init, signal: controller.signal });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      return response;
    } finally {
      clearTimeout(timer);
    }
  }

  protected async getJson<T>(path: string, timeoutMs: number): Promise<T> {
    const response = await this.request(path, {}, timeoutMs);
    return (await response.json()) as T;
  }

  protected async postJson<T>(path: string, body: unknown, timeoutMs: number, headers: Readonly<Record<string, string>> = {}): Promise<T> {
    const response = await this.request(path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...headers },
      body: JSON.stringify(body),
    }, timeoutMs);
    return (await response.json()) as T;
  }

  /** 사람이 읽을 오류 설명 */
  static describe(error: unknown): string {
    if ((error as { name?: string } | null)?.name === 'AbortError') return '시간 초과';
    if (error instanceof SyntaxError) return '응답 형식 오류';
    return `연결 실패 (${error instanceof Error ? error.message : String(error)})`;
  }
}
