import type { FruitId } from '../../process';
import { HttpClient } from '../../llm/api/HttpClient';
import type { OrderView } from '../domain/types';

export interface Orders {
  list(): Promise<readonly OrderView[]>;
  /** 마지막으로 실패한 단계의 이유. 없으면 빈 문자열 */
  failureReason(orderId: string): Promise<string>;
  reorder(orderId: string, fruits: readonly FruitId[], base: readonly FruitId[]): Promise<OrderView>;
}

/** 메인 서버의 주문. 서버에 CORS 설정이 없어 Vite 프록시를 거칩니다. */
export class OrderClient extends HttpClient implements Orders {
  constructor(basePath: string, private readonly timeoutMs: number) {
    super(() => basePath);
  }

  async list(): Promise<readonly OrderView[]> {
    const body = await this.getJson<unknown>('/orders', this.timeoutMs);
    if (!Array.isArray(body)) throw new SyntaxError('주문 목록이 아닙니다');
    return body as OrderView[];
  }

  async failureReason(orderId: string): Promise<string> {
    const log = await this.getJson<ReadonlyArray<{ readonly ok?: boolean; readonly reason?: string }>>(
      `/orders/${encodeURIComponent(orderId)}/log`, this.timeoutMs);
    return [...log].reverse().find((r) => r.ok === false)?.reason ?? '';
  }

  reorder(orderId: string, fruits: readonly FruitId[], base: readonly FruitId[]): Promise<OrderView> {
    return this.postJson(`/orders/${encodeURIComponent(orderId)}/reorder`, { fruits, base }, this.timeoutMs);
  }
}
