import { Panel, Pill } from '../../../shared/ui';
import type { OrderCard } from '../domain/cards';
import { fruitName } from '../domain/fruitNames';
import { CELL_LABELS, type CellStatus, type OrderLineView } from '../domain/orderView';
import { FruitIcon } from './FruitIcon';

const CELL_CLASS: Readonly<Record<CellStatus, string>> = {
  none: 's-none', packed: 's-put', checked: 's-seen', skewered: 's-skw', missing: 's-miss',
};

const CELL_TEXT: Readonly<Record<CellStatus, string>> = {
  ...CELL_LABELS, checked: '✓ 확인', skewered: '● 꽂음', missing: '✕ 없음',
};

function Line({ line, index, now }: { readonly line: OrderLineView; readonly index: number; readonly now: boolean }) {
  return (
    <div className={now ? 'skewer now' : 'skewer'} title={line.title}>
      <div className="lab">
        <b>꼬치 {index + 1}</b>
        <span>라운드 {index + 1}</span>
        {now ? <span className="now-mark">◀ 지금</span> : <span>{line.summary}</span>}
      </div>
      <ol>
        {line.cells.map((cell) => (
          <li key={cell.no} className={`slot ${CELL_CLASS[cell.status]}`} title={`${cell.no}번 ${fruitName(cell.fruit)}`}>
            <span className="no">{cell.no}</span>
            <FruitIcon fruit={cell.fruit} />
            <span className="fn">{fruitName(cell.fruit)}</span>
            <span className="st">{CELL_TEXT[cell.status]}</span>
          </li>
        ))}
      </ol>
    </div>
  );
}

export interface OrderPanelProps {
  /** 받은 카드 이름. 없으면 null */
  readonly cardId: string | null;
  /** 정의 파일에서 찾은 카드. 없으면 null */
  readonly card: OrderCard | null;
  readonly lines: readonly OrderLineView[];
  /** 지금 하는 꼬치(0 부터). 진행 중이 아니면 null */
  readonly current?: number | null;
}

export function OrderPanel({ cardId, card, lines, current = null }: OrderPanelProps) {
  const badge = card ? `No. ${card.number} · ${card.side}면` : 'No. —';
  return (
    <Panel
      title="주문 카드" label="주문 카드" className="order-card"
      note={<span className="card-badge">{badge}</span>}
      aside={card ? <span className="note">1번 = 손잡이 쪽</span> : <Pill kind="idle">카드 없음</Pill>}
      padded={card !== null}
    >
      {card === null
        ? (
          <div className="panel-empty">
            <b>{cardId === null ? '카드 대기 중' : `카드 정의에 없는 카드: ${cardId}`}</b>
            <span>{cardId === null ? '카드를 작업대에 올리면 FR5가 읽어요 · 카드 인식 결과를 기다리는 중' : '카드 정의 파일을 확인해 주세요'}</span>
          </div>
        )
        : lines.map((line, i) => <Line key={line.title} line={line} index={i} now={current === i} />)}
    </Panel>
  );
}
