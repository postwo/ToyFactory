/** AI 대화가 주고받는 데이터 모양 */
import type { FruitId } from '../../process';

/** AI 서버(app/voice.py)의 INTENTS · POSITIONS 와 맞춰야 합니다. */
export type Intent = 'status' | 'stop_reason' | 'remaining' | 'order' | 'kitbox' | 'reorder' | 'weather' | 'schedule' | 'analysis' | 'chat' | 'forbidden' | 'unknown';
export type Position = 'first' | 'last' | 'reverse' | 'card' | 'swap';
export type Day = 'today' | 'tomorrow';

/** AI 서버 GET /voice/weather */
export type WeatherReport = WeatherFound | { readonly found: false; readonly place: string; readonly day: Day };

export interface WeatherFound {
  readonly found: true;
  readonly place: string;
  readonly day: Day;
  readonly condition: string;
  readonly now_c: number | null;
  readonly min_c: number;
  readonly max_c: number;
  readonly rain_percent: number | null;
}

/** AI 서버 GET /voice/schedule */
export interface DaySchedule {
  readonly day: Day;
  readonly configured: boolean;
  readonly items: ReadonlyArray<{ readonly time: string; readonly title: string }>;
}

/** AI 서버 POST /voice/interpret 의 답 */
export interface Interpretation {
  readonly intent: Intent;
  readonly fruit: FruitId | null;
  readonly position: Position | null;
  /** 맞바꾸기(swap)의 두 번째 과일 */
  readonly fruit2?: FruitId | null;
  /** 일상 대화(chat)의 대답. 그 밖에는 null */
  readonly reply?: string | null;
  /** 날씨·일정을 묻는 날 */
  readonly day?: Day;
  /** 날씨를 묻는 도시: 지명 검색용 영어 이름과 말로 할 한글 이름. 없으면 기본 지역 */
  readonly place?: string | null;
  readonly place_ko?: string | null;
  readonly elapsed_s: number;
}

/** 이어지는 대화를 위해 함께 보내는 최근 말 */
export interface Turn {
  readonly role: 'user' | 'assistant';
  readonly text: string;
}

/** AI 서버 POST /voice/transcribe 의 답. 말이 없으면 text 는 빈 문자열 */
export interface Transcript {
  readonly text: string;
  readonly elapsed_s: number;
}

/** 읽은 카드에서 지금 꼬챙이(round)에 꽂을 순서 */
export interface CardLine {
  readonly card: number;
  readonly round: number;
  readonly fruits: readonly FruitId[];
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
