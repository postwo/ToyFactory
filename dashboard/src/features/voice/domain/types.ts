/** AI 대화가 주고받는 데이터 모양 */
import type { FruitId } from '../../process';

/** AI 서버(app/voice.py)의 INTENTS · POSITIONS 와 맞춰야 합니다. */
export type Intent = 'status' | 'stop_reason' | 'remaining' | 'order' | 'reorder' | 'forbidden' | 'unknown';
export type Position = 'first' | 'last' | 'reverse' | 'card';

/** AI 서버 POST /voice/interpret 의 답 */
export interface Interpretation {
  readonly intent: Intent;
  readonly fruit: FruitId | null;
  readonly position: Position | null;
  readonly elapsed_s: number;
}

/** AI 서버 POST /voice/transcribe 의 답. 말이 없으면 text 는 빈 문자열 */
export interface Transcript {
  readonly text: string;
  readonly elapsed_s: number;
}

export type OrderState = 'CREATED' | 'RUNNING' | 'PAUSED' | 'DONE' | 'FAILED' | 'ABORTED';

/** 메인 서버 GET /orders 의 한 건 */
export interface OrderView {
  readonly id: string;
  readonly state: OrderState;
  readonly fruits: readonly FruitId[];
  /** 주문을 만들 때의 순서 */
  readonly initial_fruits: readonly FruitId[];
  /** 앞에서부터 순서를 바꿀 수 없는 과일 수. 규칙은 메인 서버가 정합니다. */
  readonly fixed_count: number;
  readonly source: string;
  /** "2:watermelon:pick" 처럼 지금 단계. 다 끝나면 null */
  readonly step: string | null;
  readonly step_index: number;
  readonly step_total: number;
  readonly pause_reason: string;
}

export interface Answer {
  readonly text: string;
  /** false 면 요청을 실행하지 않고 안내만 했습니다. */
  readonly answered: boolean;
}
