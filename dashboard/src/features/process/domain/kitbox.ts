/*
 * 키트박스 칸과 완료 요약. 로봇이 알려 준 사건만으로 만들고, 집는 중·놓는 중처럼 받지 않는 값은 만들지 않습니다.
 * 칸은 실제 키트박스 칸 번호(1~5)로 그립니다. 넣는 칸은 꼬치 순서와 다릅니다 (예: 블루베리는 3번 칸).
 * 칸 번호는 ITEM_PACKED 의 slot 으로 받습니다.
 */
import { LINE_LENGTH, type OrderCard } from './cards';
import type { EventCode, FruitId, ProcessEvent } from './events';
import type { ProcessState } from './processState';
import type { StepNo } from './steps';

export interface KitCell {
  /** 키트박스 칸 번호 (1~5) */
  readonly no: number;
  /** 이 칸에 넣은 물품. 비었으면 null */
  readonly fruit: FruitId | null;
  /** 넣었지만 물품 확인에서 찾지 못함 */
  readonly missing: boolean;
}

export interface KitboxView {
  readonly cells: readonly KitCell[];
  readonly placed: number;
  readonly headline: string;
  /** 키팅이 끝난 뒤 박스가 있는 곳. 키팅 중이면 null */
  readonly where: string | null;
  /** 넣었다고 받았지만 칸 번호가 없는 물품 (예전 키팅 스크립트) */
  readonly unknownSlot: readonly FruitId[];
}

const WHERE: Partial<Readonly<Record<StepNo, string>>> = {
  5: '뚜껑 덮고 검사 중', 6: 'LIMO에 실려 이동 중', 7: '배송지 도착', 8: '배송지에서 뚜껑 여는 중',
  9: '배송지에서 물품 확인 중', 10: '배송지에서 꺼내 꽂는 중', 11: '반납 중',
};

export function kitboxView(state: ProcessState, card: OrderCard | null): KitboxView | null {
  if (state.mode === 'IDLE') return null;
  const cells = Array.from({ length: LINE_LENGTH }, (_, i) => {
    const fruit = state.kitSlots[i + 1] ?? null;
    return { no: i + 1, fruit, missing: fruit !== null && state.items[fruit] === 'missing' };
  });
  const inSlots = new Set(cells.flatMap((cell) => (cell.fruit ? [cell.fruit] : [])));
  const line = card?.lines[state.round - 1]?.fruits ?? [];
  const unknownSlot = line.filter((fruit) => state.items[fruit] === 'packed' && !inSlots.has(fruit));
  const placed = inSlots.size + unknownSlot.length;
  const step = state.step;
  const base = { cells, placed, unknownSlot };
  if (step === null || step < 3) return { ...base, headline: '키팅 준비 중', where: null };
  if (step <= 4) return { ...base, headline: placed >= LINE_LENGTH ? '키트박스 완성' : `물품 담는 중 · ${placed} / ${LINE_LENGTH}`, where: null };
  return { ...base, headline: '키트박스 완성', where: WHERE[step] ?? null };
}

export interface DoneSummary {
  readonly totalS: number | null;
  /** 2라운드 시작을 못 봤으면 null */
  readonly roundS: readonly [number | null, number | null];
  readonly retries: number;
  readonly personStops: number;
  readonly pauses: number;
}

const count = (history: readonly ProcessEvent[], code: EventCode, since: number) =>
  history.filter((event) => event.code === code && event.time >= since).length;

/** round2At 은 2라운드 첫 막대가 시작한 시각(ms) */
export function doneSummary(state: ProcessState, history: readonly ProcessEvent[], round2At: number | null): DoneSummary {
  const { startedAt, endedAt } = state;
  const known = startedAt !== null && endedAt !== null;
  const since = startedAt ?? -Infinity;
  return {
    totalS: known ? (endedAt - startedAt) / 1000 : null,
    roundS: known && round2At !== null ? [(round2At - startedAt) / 1000, (endedAt - round2At) / 1000] : [null, null],
    retries: count(history, 'PACK_RETRY', since),
    personStops: count(history, 'PERSON_STOP', since),
    pauses: count(history, 'OPERATOR_PAUSE', since),
  };
}
