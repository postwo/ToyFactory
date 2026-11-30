/** 답은 AI 가 아니라 메인 서버의 주문 값으로 여기서 만듭니다. */
import { FRUIT_NAMES, fruitList, numberedList, skillName, STATE_NAMES } from './labels';
import { progress } from './progress';
import type { Answer, Intent, OrderView } from './types';

export type QueryIntent = Extract<Intent, 'status' | 'stop_reason' | 'remaining' | 'order'>;

export const refuse = (text: string): Answer => ({ text, answered: false });
const tell = (text: string): Answer => ({ text, answered: true });

export const REFUSALS: Readonly<Record<'forbidden' | 'unknown', Answer>> = {
  forbidden: refuse('죄송합니다. 정지·재개·안전 설정, 과일 추가·삭제, 로봇 조작은 말로 도와드릴 수 없습니다. 화면의 버튼이나 비상 정지 버튼을 사용해 주세요.'),
  unknown: refuse('죄송합니다. 잘 이해하지 못했습니다. 지금 상태나 남은 개수, 꽂는 순서를 물어보시거나, 순서를 바꿔 달라고 말씀해 주세요.'),
};

export const NO_ORDER = '메인 서버에 주문이 없습니다.';

/** failure 는 실패한 주문의 마지막 실패 이유(주문 로그). 없으면 빈 문자열 */
export function answerQuery(intent: QueryIntent, order: OrderView | null, failure = ''): Answer {
  if (!order) return tell(NO_ORDER);
  const total = order.fruits.length;
  const { done, current, skill } = progress(order);
  const now = current === null ? skillName(skill) : `${current + 1}번째 ${FRUIT_NAMES[order.fruits[current]]} · ${skillName(skill)}`;
  switch (intent) {
    case 'status':
      if (order.state === 'CREATED') return tell(`주문이 만들어졌고 아직 시작 전입니다. 과일은 ${total}개입니다.`);
      if (order.state === 'DONE') return tell(`주문을 마쳤습니다. 과일 ${total}개를 모두 꽂았습니다.`);
      return tell(`${STATE_NAMES[order.state]}입니다. 지금 단계는 ${now}이고, ${total}개 중 ${done}개를 꽂았습니다.`);
    case 'stop_reason':
      if (order.state === 'PAUSED') return tell(`${now} 단계에서 멈췄습니다. 이유: ${order.pause_reason || '기록 없음'}`);
      if (order.state === 'FAILED') return tell(`${now} 단계에서 실패했습니다. 이유: ${failure || '기록 없음'}`);
      if (order.state === 'ABORTED') return tell(`${now} 단계에서 중단됐습니다.`);
      return tell(`지금은 멈춰 있지 않습니다. 상태: ${STATE_NAMES[order.state]}`);
    case 'remaining':
      if (done >= total) return tell(`남은 과일이 없습니다. ${total}개를 모두 꽂았습니다.`);
      return tell(`${total}개 중 ${done}개를 꽂았고 ${total - done}개 남았습니다: ${fruitList(order.fruits.slice(done))}`);
    case 'order':
      return tell(`꽂는 순서는 ${numberedList(order.fruits)} 입니다.`);
  }
}
