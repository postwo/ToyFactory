import { Sheet, StatusBadge } from '../../../shared/ui';
import { skillName, STATE_NAMES } from '../domain/labels';
import { progress } from '../domain/progress';
import type { OrderState } from '../domain/types';
import { FruitRow } from './FruitRow';
import { useVoiceState } from './VoiceContext';

const TONE: Record<OrderState, 'go' | 'wait' | 'fault' | 'hold'> = {
  CREATED: 'hold', RUNNING: 'go', PAUSED: 'wait', DONE: 'go', FAILED: 'fault', ABORTED: 'fault',
};

export function PlanSheet() {
  const { order, orderError } = useVoiceState();
  const view = order ? progress(order) : null;
  return (
    <Sheet title="현재 주문" meta="GET /orders" aside={order ? <StatusBadge tone={TONE[order.state]}>{STATE_NAMES[order.state]}</StatusBadge> : undefined}>
      {!order || !view ? (
        <p className="muted">{orderError ? `메인 서버: ${orderError}` : '메인 서버에 주문이 없습니다.'}</p>
      ) : (
        <>
          <dl className="ai-cell">
            <dt>주문</dt>
            <dd className="mono">{order.id}</dd>
            <dt>지금 단계</dt>
            <dd>{skillName(view.skill) || '—'}</dd>
            <dt>꽂은 과일</dt>
            <dd>{view.done} / {order.fruits.length}</dd>
            {order.pause_reason && <><dt>멈춘 이유</dt><dd>{order.pause_reason}</dd></>}
          </dl>
          <FruitRow fruits={order.fruits} mark={(i) => (i < view.done ? 'done' : i === view.current ? 'now' : undefined)} />
        </>
      )}
    </Sheet>
  );
}
