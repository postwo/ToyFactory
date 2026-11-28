import type { OrderCard } from '../domain/cards';
import { CELL_LABELS, type OrderLineView } from '../domain/orderView';
import { FruitIcon } from './FruitIcon';

function Line({ line }: { readonly line: OrderLineView }) {
  return (
    <div className="p-line">
      <h4>{line.title} <small>· {line.summary}</small></h4>
      <ol>
        {line.cells.map((cell) => (
          <li key={cell.no} className={`status-${cell.status}`}>
            <em>{cell.no}</em>
            <FruitIcon fruit={cell.fruit} />
            <span>{cell.fruit}</span>
            <b>{CELL_LABELS[cell.status]}</b>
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
}

export function OrderPanel({ cardId, card, lines }: OrderPanelProps) {
  return (
    <section className="p-card p-panel p-order" aria-label="주문 카드">
      <h3>
        <span>주문 카드 <span className="p-no">{card ? `No. ${card.number}` : 'No. —'}</span></span>
        <small>{card ? `${card.side} 면` : ''}</small>
      </h3>
      {card === null
        ? <p className="p-empty">{cardId === null ? '— · 카드 인식 결과를 기다리는 중' : `카드 정의에 없는 카드: ${cardId}`}</p>
        : lines.map((line) => <Line key={line.title} line={line} />)}
    </section>
  );
}
