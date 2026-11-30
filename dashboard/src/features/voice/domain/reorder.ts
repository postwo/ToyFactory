/** "레몬 먼저" 같은 요청으로 바뀔 순서를 만듭니다. 바꿀 수 있는지의 최종 판단은 메인 서버가 합니다. */
import type { FruitId } from '../../process';
import { FRUIT_NAMES } from './labels';
import type { Interpretation, OrderView } from './types';

export interface Proposal {
  readonly orderId: string;
  /** 요청할 때의 순서. 그 사이 바뀌었으면 메인 서버가 거절합니다. */
  readonly base: readonly FruitId[];
  readonly fruits: readonly FruitId[];
  readonly fixedCount: number;
}

export type ProposalResult = { readonly ok: true; readonly proposal: Proposal } | { readonly ok: false; readonly reason: string };

const no = (reason: string): ProposalResult => ({ ok: false, reason: `죄송합니다. ${reason} 그래서 바꾸지 않았습니다.` });
const CHANGEABLE: ReadonlyArray<OrderView['state']> = ['CREATED', 'RUNNING', 'PAUSED'];

/** pool 을 order 에 나온 차례대로 다시 늘어놓습니다. used 만큼은 order 에서 먼저 뺍니다. */
function restore(order: readonly FruitId[], used: readonly FruitId[], pool: readonly FruitId[]): FruitId[] {
  const rest = [...order];
  used.forEach((f) => {
    const at = rest.indexOf(f);
    if (at >= 0) rest.splice(at, 1);
  });
  return rest.length === pool.length ? rest : [...pool];
}

export function propose(order: OrderView | null, said: Pick<Interpretation, 'fruit' | 'position'>): ProposalResult {
  if (!order) return no('메인 서버에 주문이 없습니다.');
  if (!CHANGEABLE.includes(order.state)) return no('끝난 주문은 순서를 바꿀 수 없습니다.');
  const head = order.fruits.slice(0, order.fixed_count);
  const tail = order.fruits.slice(order.fixed_count);
  if (tail.length < 2) return no('순서를 바꿀 수 있는 과일이 남아 있지 않습니다.');

  const { fruit, position } = said;
  let next: FruitId[];
  switch (position) {
    case 'reverse':
      next = [...tail].reverse();
      break;
    case 'card':
      next = restore(order.initial_fruits, head, tail);
      break;
    case 'first':
    case 'last': {
      if (!fruit) return no('어떤 과일인지 이름을 말해 주세요.');
      const at = tail.indexOf(fruit);
      if (at < 0) return no(head.includes(fruit) ? `${FRUIT_NAMES[fruit]}은(는) 이미 꽂았거나 작업 중입니다.` : `${FRUIT_NAMES[fruit]}은(는) 이번 주문에 없습니다.`);
      const others = tail.filter((_, i) => i !== at);
      next = position === 'first' ? [fruit, ...others] : [...others, fruit];
      break;
    }
    default:
      return no('어떻게 바꿀지 알 수 없습니다. "OO 먼저", "OO 마지막", "반대로", "카드대로"처럼 말해 주세요.');
  }
  if (next.every((f, i) => f === tail[i])) return no('이미 그 순서입니다.');
  return { ok: true, proposal: { orderId: order.id, base: order.fruits, fruits: [...head, ...next], fixedCount: head.length } };
}
