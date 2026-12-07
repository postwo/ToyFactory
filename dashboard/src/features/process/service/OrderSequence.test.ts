import { describe, expect, it } from 'vitest';
import { Store } from '../../../shared/lib/Store';
import { OrderSequence } from './OrderSequence';

const timers = { after: () => () => undefined, every: () => () => undefined };

describe('OrderSequence', () => {
  it('주문 순서를 읽고, 카드가 지워지면 순서도 지운다', async () => {
    const card = new Store<string | null>('a');
    let fruits = ['lemon', 'grape'];
    const sequence = new OrderSequence(async () => [{ id: 'o-1', state: 'RUNNING', source: 'skewer', fruits }], card, timers);
    sequence.start();
    await sequence.refresh();
    fruits = ['grape', 'lemon'];
    await sequence.refresh();
    expect(sequence.fruits.getSnapshot()).toEqual([['grape', 'lemon']]);
    fruits = ['kiwi', 'orange'];
    await sequence.refresh();
    expect(sequence.fruits.getSnapshot()).toEqual([['grape', 'lemon'], ['kiwi', 'orange']]);
    card.set(null);
    expect(sequence.fruits.getSnapshot()).toEqual([]);
  });
});
