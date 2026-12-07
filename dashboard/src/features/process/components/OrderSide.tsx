import { useStore } from '../../../shared/hooks/useStore';
import { findCard } from '../domain/cards';
import { doneSummary, kitboxView } from '../domain/kitbox';
import { orderLines } from '../domain/orderView';
import { applySequence } from '../domain/sequence';
import { stepCells } from '../domain/stepBar';
import { layoutTimeline } from '../domain/timeline';
import { describeProcess } from '../domain/viewModel';
import { CARD_CATALOG } from '../service/cardCatalog';
import { ActionNotice } from './ActionNotice';
import { DonePanel, KitboxPanel } from './KitboxPanel';
import { OrderPanel } from './OrderPanel';
import { useProcessServices } from './ProcessContext';
import { StepBar } from './StepBar';
import './process.css';

/** 실시간 관제 맨 위: 단계 진행과 작업자 조치 알림 */
export function ProcessOverview() {
  const { store, liveStore, commander } = useProcessServices();
  const { process } = useStore(store.snapshot);
  const command = useStore(commander.status);
  return (
    <>
      <StepBar cells={stepCells(process)} alarm={process.mode === 'ESTOP'} />
      <ActionNotice
        state={process} task={describeProcess(process).task} command={command} replaying={liveStore !== null}
        onCommand={(next) => commander.send(next)}
      />
    </>
  );
}

/** Unity 화면 오른쪽: 주문 카드와 키트박스(완료면 결과 요약) */
export function OrderSide() {
  const { store, card: cards, sequence, timeline, clock } = useProcessServices();
  const { process, history } = useStore(store.snapshot);
  const record = useStore(timeline.record);
  const cardId = useStore(cards.cardId);
  const fruits = useStore(sequence.fruits);
  const found = cardId === null ? null : findCard(CARD_CATALOG, cardId);
  const card = found ? applySequence(found, fruits) : found;
  const active = process.mode !== 'IDLE' && process.mode !== 'DONE';
  let bottom;
  if (process.mode === 'DONE') {
    const round2At = record?.segments.find((segment) => segment.round === 2)?.start ?? null;
    const longest = record ? layoutTimeline(record, clock.now()).longest : null;
    bottom = <DonePanel summary={doneSummary(process, history, round2At)} longest={longest} />;
  } else {
    bottom = <KitboxPanel view={kitboxView(process, card)} />;
  }
  return (
    <div className="stack">
      <OrderPanel cardId={cardId} card={card} lines={card ? orderLines(process, card) : []} current={active ? process.round - 1 : null} />
      {bottom}
    </div>
  );
}
