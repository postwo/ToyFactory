import { Panel, Pill, type PillKind } from '../../../shared/ui/Panel';
import { skillName, STATE_NAMES } from '../domain/labels';
import { progress } from '../domain/progress';
import type { OrderState } from '../domain/types';
import { FruitRow } from './FruitRow';
import { useVoiceState } from './VoiceContext';

const KIND: Record<OrderState, PillKind> = {
  CREATED: 'idle', RUNNING: 'ok', PAUSED: 'wait', DONE: 'ok', FAILED: 'fail', ABORTED: 'fail',
};

export function PlanSheet() {
  const { order, orderError } = useVoiceState();
  const view = order ? progress(order) : null;
  return (
    <Panel title="현재 주문" note="GET /orders" aside={order ? <Pill kind={KIND[order.state]}>{STATE_NAMES[order.state]}</Pill> : undefined}>
      {!order || !view ? (
        <p className="muted ai-none">{orderError ? `메인 서버: ${orderError}` : '메인 서버에 주문이 없습니다.'}</p>
      ) : (
        <>
          <dl className="ai-cell">
            <dt>주문</dt>
            <dd className="mono">{order.id}</dd>
            <dt>지금 단계</dt>
            <dd>{skillName(view.skill) || '—'}</dd>
            <dt>조립한 과일</dt>
            <dd>{view.done} / {order.fruits.length}</dd>
            {order.pause_reason && <><dt>멈춘 이유</dt><dd>{order.pause_reason}</dd></>}
          </dl>
          <p className="muted ai-sub">조립 순서 (1번 = 손잡이 쪽)</p>
          <FruitRow fruits={order.fruits} mark={(i) => (i < view.done ? 'done' : i === view.current ? 'now' : undefined)} />
        </>
      )}
    </Panel>
  );
}
