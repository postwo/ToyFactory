import { useStore } from '../../../shared/hooks/useStore';
import { findCard } from '../domain/cards';
import { qualityGates } from '../domain/gates';
import { orderLines } from '../domain/orderView';
import { CARD_CATALOG } from '../service/cardCatalog';
import { GatePanel } from './GatePanel';
import { OrderPanel } from './OrderPanel';
import { useProcessServices } from './ProcessContext';
import './process.css';

/** Unity 화면 오른쪽: 주문 카드와 품질 게이트 */
export function OrderSide() {
  const { store, card: cards } = useProcessServices();
  const { process } = useStore(store.snapshot);
  const cardId = useStore(cards.cardId);
  const card = cardId === null ? null : findCard(CARD_CATALOG, cardId);
  return (
    <div className="process">
      <OrderPanel cardId={cardId} card={card} lines={card ? orderLines(process, card) : []} />
      <GatePanel gates={qualityGates(process)} />
    </div>
  );
}
