import type { OrderView } from './types';

export interface Progress {
  /** 다 꽂은 과일 수 */
  readonly done: number;
  /** 지금 다루는 과일의 위치(0 부터). 과일 단계가 아니면 null */
  readonly current: number | null;
  readonly skill: string | null;
}

export function progress(order: OrderView): Progress {
  const total = order.fruits.length;
  if (order.state === 'DONE' || order.step === null) return { done: total, current: null, skill: null };
  const [first, , skill] = order.step.split(':');
  if (skill) {
    const index = Number(first) - 1;
    return { done: index, current: index, skill };
  }
  const after = order.step === 'close_lid' || order.step === 'release';
  return { done: after ? total : 0, current: null, skill: order.step };
}

/** 진행 중인 주문이 있으면 그것, 없으면 가장 최근 주문 */
export function currentOrder(orders: readonly OrderView[]): OrderView | null {
  return [...orders].reverse().find((o) => o.state === 'RUNNING' || o.state === 'PAUSED') ?? orders[orders.length - 1] ?? null;
}
