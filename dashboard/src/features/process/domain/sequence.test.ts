import { describe, expect, it } from 'vitest';
import { CARD_CATALOG } from '../service/cardCatalog';
import { findCard, type OrderCard } from './cards';
import { applySequence, skewerOrder } from './sequence';

const order = (patch: object) => ({ id: 'o-1', state: 'RUNNING', source: 'skewer', fruits: ['lemon', 'grape'], ...patch });

describe('바뀐 꼬챙이 순서', () => {
  it('실행 중인 꼬챙이 주문을 고르고, 따라가던 주문은 끝난 뒤에도 받는다', () => {
    expect(skewerOrder([order({})], null)?.id).toBe('o-1');
    expect(skewerOrder([order({ state: 'DONE' })], null)).toBeNull();
    expect(skewerOrder([order({ state: 'DONE' })], 'o-1')?.id).toBe('o-1');
    expect(skewerOrder([order({ source: 'dashboard' })], null)).toBeNull();
    expect(skewerOrder({}, null)).toBeNull();
  });

  it('과일 구성이 같은 줄만 새 순서로 바꾼다', () => {
    const card = findCard(CARD_CATALOG, Object.keys(CARD_CATALOG.cards)[0]!) as OrderCard;
    const [first, second] = card.lines;
    const reversed = [...first!.fruits].reverse();
    const next = applySequence(card, [reversed]);
    expect(next.lines[0]!.fruits).toEqual(reversed);
    expect(next.lines[1]).toBe(second);
    expect(applySequence(card, [['lemon']])).toBe(card);
    expect(applySequence(card, [])).toBe(card);
  });
});
