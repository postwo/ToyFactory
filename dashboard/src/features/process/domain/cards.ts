/*
 * 주문 카드. 토픽으로는 카드 이름(card_id)만 받고 내용은 로봇과 함께 쓰는 정의 파일에서 찾습니다.
 * 정의: ros/vision/cards/card_orders.json — first = 카드 번호 옆(오른쪽) 꼬치 = 1라운드,
 * second = 왼쪽 꼬치 = 2라운드. 각 줄의 0번이 손잡이 쪽입니다.
 */
import { FRUIT_IDS, type FruitId, type Round } from './events';

export const LINE_LENGTH = 5;

export interface CardLine {
  readonly round: Round;
  readonly fruits: readonly FruitId[];
}

export interface OrderCard {
  readonly id: string;
  readonly number: number;
  /** 같은 번호 카드의 두 면 */
  readonly side: string;
  readonly lines: readonly [CardLine, CardLine];
}

/** 정의 파일에서 쓰는 부분 */
export interface CardCatalog {
  readonly cards: Readonly<Record<string, { readonly first: readonly string[]; readonly second: readonly string[] }>>;
}

const CARD_ID = /^card_(\d+)_([a-z])$/;

const isFruit = (value: string): value is FruitId => (FRUIT_IDS as readonly string[]).includes(value);

const isLine = (fruits: readonly string[]): fruits is readonly FruitId[] => fruits.length === LINE_LENGTH && fruits.every(isFruit);

/** 정의에 없거나 내용이 틀리면 null */
export function findCard(catalog: CardCatalog, id: string): OrderCard | null {
  const match = CARD_ID.exec(id);
  if (!match || !Object.prototype.hasOwnProperty.call(catalog.cards, id)) return null;
  const { first, second } = catalog.cards[id]!;
  if (!isLine(first) || !isLine(second)) return null;
  return {
    id,
    number: Number(match[1]),
    side: match[2]!,
    lines: [{ round: 1, fruits: first }, { round: 2, fruits: second }],
  };
}

/** glr_interfaces/CardOrder 메시지에서 카드 이름을 꺼냅니다. */
export function parseCardMessage(message: unknown): string | null {
  const id = (message as { card_id?: unknown } | null)?.card_id;
  return typeof id === 'string' && id.trim() ? id.trim() : null;
}
