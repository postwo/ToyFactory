import { describe, expect, it } from 'vitest';
import { Store } from '../../../shared/lib/Store';
import { memoryStorage } from '../../../shared/lib/memoryStorage';
import { SessionSaved, type KeyValueStorage } from '../../../shared/lib/SessionSaved';
import type { TopicSource } from '../../../shared/rosbridge';
import { CardStore } from './CardStore';
import type { SafetyServer } from './MainServerClient';
import { ProcessStore, type ProcessSnapshot } from './ProcessStore';
import { SafetyController } from './SafetyController';
import { TimelineRecorder } from './TimelineRecorder';

const source: TopicSource = { state: new Store<never>(undefined as never), subscribe: () => () => undefined };

function open(storage: KeyValueStorage) {
  const store = new ProcessStore(source, '/state_event', { now: () => 1000 }, new SessionSaved<ProcessSnapshot>(storage, 'process'));
  const card = new CardStore(source, '/perception/card_order', store, new SessionSaved(storage, 'card'));
  const timeline = new TimelineRecorder(store, new SessionSaved(storage, 'timeline'));
  card.start();
  timeline.start();
  return { store, card, timeline };
}

const server = (estop: boolean): SafetyServer => ({
  emergencyStop: async () => ({ estop: true }), reset: async () => ({ estop: false }), status: async () => ({ estop }),
});

describe('새로고침 뒤의 공정 화면', () => {
  it('단계·카드·키트박스·사건 목록·타임라인을 되살린다', () => {
    const storage = memoryStorage();
    const before = open(storage);
    before.store.apply({ time: 1000, code: 'OPERATOR_START' });
    before.store.apply({ time: 2000, code: 'CARD_PARSED', cardId: 'card_16_a' });
    before.store.apply({ time: 3000, code: 'ITEM_PACKED', fruit: 'strawberry', slot: 1 });

    const after = open(storage);
    expect(after.store.snapshot.getSnapshot()).toEqual(before.store.snapshot.getSnapshot());
    expect(after.store.snapshot.getSnapshot().process.kitSlots).toEqual({ 1: 'strawberry' });
    expect(after.card.cardId.getSnapshot()).toBe('card_16_a');
    expect(after.timeline.record.getSnapshot()).toEqual(before.timeline.record.getSnapshot());
  });

  it('저장한 값이 깨졌으면 처음 상태로 연다', () => {
    const { store, card } = open(memoryStorage({ 'toyfactory.v1.process': '{', 'toyfactory.v1.card': '5' }));
    expect(store.snapshot.getSnapshot().process.mode).toBe('IDLE');
    expect(card.cardId.getSnapshot()).toBeNull();
  });

  it('되살린 비상 정지는 서버를 따른다', async () => {
    const storage = memoryStorage();
    open(storage).store.apply({ time: 1000, code: 'ESTOP_BUTTON' });

    const still = open(storage).store;
    await new SafetyController(server(true), still).sync();
    expect(still.snapshot.getSnapshot().process.mode).toBe('ESTOP');
    expect(still.snapshot.getSnapshot().history).toHaveLength(1);

    const released = open(storage).store;
    await new SafetyController(server(false), released).sync();
    expect(released.snapshot.getSnapshot().process.mode).toBe('IDLE');
  });
});
