/** 답은 AI 가 아니라 메인 서버의 주문 값으로 여기서 만듭니다. 소리로 읽으므로 대화하듯 씁니다. */
import { count, josa } from './korean';
import { FRUIT_NAMES, fruitList, skillDoing } from './labels';
import { progress } from './progress';
import type { Answer, CardLine, Intent, OrderView } from './types';

export type QueryIntent = Extract<Intent, 'status' | 'stop_reason' | 'remaining' | 'order'>;

export const refuse = (text: string): Answer => ({ text, answered: false });
const tell = (text: string): Answer => ({ text, answered: true });

export const REFUSALS: Readonly<Record<'forbidden' | 'unknown', Answer>> = {
  forbidden: refuse('죄송해요, 비상 정지 해제나 안전 설정, 과일 추가, 로봇 직접 조작은 말로 도와드릴 수 없어요. 시작이나 정지는 "시작해", "정지", "비상정지"처럼 짧게 말씀해 주세요.'),
  unknown: refuse('죄송해요, 잘 못 알아들었어요. 지금 상태나 남은 과일, 키트박스에 담긴 것을 물어보시거나, 순서를 바꿔 달라고 말씀해 주세요.'),
};

export const NO_ORDER = '아직 들어온 주문이 없어요.';
export const NO_CARD = '아직 읽은 카드가 없어요. 시작해서 카드를 읽고 나면 조립 순서를 알려 드릴게요.';

export const answerCard = ({ card, round, fruits }: CardLine): Answer =>
  tell(`카드 ${card}번이에요. 지금 ${round}번 꼬챙이 조립 순서는 ${fruitList(fruits)} 순이에요.`);

/** failure 는 실패한 주문의 마지막 실패 이유(주문 로그). 없으면 빈 문자열 */
export function answerQuery(intent: QueryIntent, order: OrderView | null, failure = ''): Answer {
  if (!order) return tell(NO_ORDER);
  const total = order.fruits.length;
  const { done, current, skill } = progress(order);
  const fruit = current === null ? '' : `${count(current + 1)} 번째 과일인 ${FRUIT_NAMES[order.fruits[current]]} 차례이고, `;
  const doing = `${fruit}지금은 ${skillDoing(skill)} 중`;
  switch (intent) {
    case 'status':
      if (order.state === 'CREATED') return tell(`주문은 들어왔는데 아직 시작 전이에요. 과일은 모두 ${count(total)} 개예요.`);
      if (order.state === 'DONE') return tell(`다 끝났어요. 과일 ${count(total)} 개를 모두 조립했어요.`);
      if (order.state === 'PAUSED') return tell(`지금은 잠시 멈춰 있어요. ${count(total)} 개 중에 ${done}개를 조립한 상태예요.`);
      if (order.state !== 'RUNNING') return tell(`작업이 끝까지 가지 못했어요. ${count(total)} 개 중에 ${done}개를 조립했어요.`);
      return tell(`${doing}이에요. 지금까지 ${count(total)} 개 중에 ${done}개를 조립했어요.`);
    case 'stop_reason':
      if (order.state === 'PAUSED') return tell(`${skillDoing(skill)} 중에 멈췄어요. 이유는 ${order.pause_reason || '기록에 없어요'}.`);
      if (order.state === 'FAILED') return tell(`${skillDoing(skill)} 중에 실패했어요. 이유는 ${failure || '기록에 없어요'}.`);
      if (order.state === 'ABORTED') return tell(`${skillDoing(skill)} 중에 작업이 중단됐어요.`);
      return tell('지금은 멈춰 있지 않아요.');
    case 'remaining': {
      if (done >= total) return tell(`남은 과일은 없어요. ${count(total)} 개를 모두 조립했어요.`);
      const rest = order.fruits.slice(done);
      return tell(`이제 ${count(rest.length)} 개 남았어요. ${josa(fruitList(rest), '이', '가')} 남아 있어요.`);
    }
    case 'order':
      return tell(`${fruitList(order.fruits)} 순서로 조립할게요.`);
  }
}
