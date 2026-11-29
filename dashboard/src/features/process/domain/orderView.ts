/* 주문 카드의 칸 상태(명세 4장). 로봇이 알려 준 것만 표시하고, 공정 단계로 추측하지 않습니다. */
import { LINE_LENGTH, type CardLine, type OrderCard } from './cards';
import type { FruitId, Round } from './events';
import type { ProcessState } from './processState';

export type CellStatus = 'none' | 'packed' | 'checked' | 'skewered' | 'missing';

export const CELL_LABELS: Readonly<Record<CellStatus, string>> = {
  none: '—', packed: '담음', checked: '확인', skewered: '꽂음', missing: '없음',
};

export function cellStatus(state: ProcessState, fruit: FruitId, round: Round): CellStatus {
  const progress = state.items[fruit];
  if (progress === 'skewered' || progress === 'missing') return progress;
  if (state.matchedRounds.includes(round)) return 'checked';
  return progress === 'packed' ? 'packed' : 'none';
}

export interface OrderCell {
  /** 손잡이 쪽부터 1 */
  readonly no: number;
  readonly fruit: FruitId;
  readonly status: CellStatus;
}

export interface OrderLineView {
  readonly title: string;
  readonly summary: string;
  readonly cells: readonly OrderCell[];
}

const LINE_TITLES: Readonly<Record<Round, string>> = {
  1: '그림 1 (오른쪽) → 꼬챙이 1',
  2: '그림 2 (왼쪽) → 꼬챙이 2',
};

function summaryOf(cells: readonly OrderCell[]): string {
  const count = (status: CellStatus) => cells.filter((cell) => cell.status === status).length;
  if (count('skewered')) return `꼬챙이 ${count('skewered')}/${LINE_LENGTH}`;
  if (count('missing')) return '불일치';
  if (count('checked')) return `확인 ${count('checked')}/${LINE_LENGTH}`;
  if (count('packed')) return `담음 ${count('packed')}/${LINE_LENGTH}`;
  return '대기';
}

function lineView(state: ProcessState, line: CardLine): OrderLineView {
  const cells = line.fruits.map((fruit, i) => ({ no: i + 1, fruit, status: cellStatus(state, fruit, line.round) }));
  return { title: LINE_TITLES[line.round], summary: summaryOf(cells), cells };
}

export const orderLines = (state: ProcessState, card: OrderCard): OrderLineView[] =>
  card.lines.map((line) => lineView(state, line));
