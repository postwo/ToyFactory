/** 시험에서 쓰는 주문 한 건 */
import type { OrderView } from './domain/types';

export const order = (patch: Partial<OrderView> = {}): OrderView => ({
  id: 'o-1', state: 'RUNNING', fruits: ['watermelon', 'kiwi', 'lemon', 'grape'], initial_fruits: ['watermelon', 'kiwi', 'lemon', 'grape'],
  fixed_count: 2, source: 'manual', step: '2:kiwi:pick', step_index: 8, step_total: 20, pause_reason: '', ...patch,
});
