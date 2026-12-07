/* 토톡으로 바꾼 꼬챙이 순서를 주문 카드에 반영합니다. 순서는 메인 서버의 주문(source=skewer)이 알려 줍니다. */
import type { OrderCard } from './cards';
import { FRUIT_IDS, type FruitId } from './events';

export interface SequencedOrder {
  readonly id: string;
  readonly state: string;
  readonly fruits: readonly FruitId[];
}

const ACTIVE = ['RUNNING', 'PAUSED'];

export const isFruitList = (value: unknown): value is readonly FruitId[] =>
  Array.isArray(value) && value.every((v) => (FRUIT_IDS as readonly unknown[]).includes(v));

/** 지금 꽂는 중인 꼬챙이 주문. 한 번 따라가기 시작한 주문(followed)은 끝난 뒤의 마지막 순서까지 받습니다. */
export function skewerOrder(body: unknown, followed: string | null): SequencedOrder | null {
  if (!Array.isArray(body)) return null;
  const orders = (body as ReadonlyArray<Record<string, unknown> | null>).filter(
    (o): o is Record<string, unknown> => o !== null && o.source === 'skewer' && typeof o.id === 'string'
      && typeof o.state === 'string' && isFruitList(o.fruits));
  const found = [...orders].reverse().find((o) => ACTIVE.includes(o.state as string)) ?? orders.find((o) => o.id === followed);
  return found ? (found as unknown as SequencedOrder) : null;
}

const key = (fruits: readonly FruitId[]) => [...fruits].sort().join();

/** 라운드마다 주문이 따로라서, 과일 구성이 같은 순서는 새 것으로 바꾸고 다른 것은 남깁니다. */
export function remember(known: readonly (readonly FruitId[])[], next: readonly FruitId[]): readonly (readonly FruitId[])[] {
  const found = known.find((fruits) => key(fruits) === key(next));
  if (found?.join() === next.join()) return known;
  return [...known.filter((fruits) => fruits !== found), next];
}

/** 과일 구성이 같은 꼬치 줄만 새 순서로 바꿉니다. 맞는 줄이 없으면 카드 그대로입니다. */
export function applySequence(card: OrderCard, known: readonly (readonly FruitId[])[]): OrderCard {
  let changed = false;
  const lines = card.lines.map((line) => {
    const fruits = known.find((candidate) => key(candidate) === key(line.fruits));
    if (!fruits) return line;
    changed = true;
    return { ...line, fruits };
  });
  return changed ? { ...card, lines: lines as unknown as OrderCard['lines'] } : card;
}
