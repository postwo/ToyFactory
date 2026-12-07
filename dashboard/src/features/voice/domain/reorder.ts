/** "레몬 먼저" 같은 요청으로 바뀔 순서를 만듭니다. 바꿀 수 있는지의 최종 판단은 메인 서버가 합니다. */
import type { FruitId } from '../../process';
import { josa } from './korean';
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

const no = (reason: string): ProposalResult => ({ ok: false, reason: `죄송해요, ${reason} 그래서 순서는 그대로 둘게요.` });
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

export function propose(order: OrderView | null, said: Pick<Interpretation, 'fruit' | 'fruit2' | 'position'>): ProposalResult {
  if (!order) return no('아직 들어온 주문이 없어요.');
  if (!CHANGEABLE.includes(order.state)) return no('끝난 주문은 순서를 바꿀 수 없어요.');
  const head = order.fruits.slice(0, order.fixed_count);
  const tail = order.fruits.slice(order.fixed_count);
  if (tail.length < 2) return no('순서를 바꿀 수 있는 과일이 남아 있지 않아요.');

  const { fruit, fruit2, position } = said;
  const missing = (f: FruitId) => no(head.includes(f) ? `${josa(FRUIT_NAMES[f], '은', '는')} 이미 조립했거나 작업 중이에요.` : `${josa(FRUIT_NAMES[f], '은', '는')} 이번 주문에 없어요.`);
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
      if (!fruit) return no('어떤 과일인지 이름을 말씀해 주세요.');
      const at = tail.indexOf(fruit);
      if (at < 0) return missing(fruit);
      const others = tail.filter((_, i) => i !== at);
      next = position === 'first' ? [fruit, ...others] : [...others, fruit];
      break;
    }
    case 'swap': {
      if (!fruit || !fruit2 || fruit === fruit2) return no('맞바꿀 과일 두 개의 이름을 말씀해 주세요.');
      const a = tail.indexOf(fruit);
      const b = tail.indexOf(fruit2);
      if (a < 0) return missing(fruit);
      if (b < 0) return missing(fruit2);
      next = tail.map((f, i) => (i === a ? fruit2 : i === b ? fruit : f));
      break;
    }
    default:
      return no('어떻게 바꿀지 모르겠어요. 먼저, 마지막, 맞바꾸기, 반대로, 카드대로처럼 말씀해 주세요.');
  }
  if (next.every((f, i) => f === tail[i])) return no('이미 그 순서예요.');
  return { ok: true, proposal: { orderId: order.id, base: order.fruits, fruits: [...head, ...next], fixedCount: head.length } };
}
