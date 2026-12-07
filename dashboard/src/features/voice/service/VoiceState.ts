/** 화면에 보이는 상태와, 대화·처리 로그를 쌓는 방법 */
import type { Proposal } from '../domain/reorder';
import type { Interpretation, OrderView } from '../domain/types';

export interface Message {
  readonly id: number;
  readonly time: string;
  /** ignored: 들었지만 이름을 부르지 않아 처리하지 않은 말 */
  readonly kind: 'worker' | 'robot' | 'error' | 'ignored';
  readonly text: string;
}

export type Result = '응답' | '안내만' | '확인 대기' | '적용' | '취소' | '오류';

export interface LogEntry {
  readonly id: number;
  readonly time: string;
  readonly said: string;
  readonly intent: string;
  readonly result: Result;
  readonly seconds: number | null;
}

/** 승인을 기다리는 것: 순서 변경, 또는 로봇을 움직이는 명령 */
export type Change =
  | { readonly type: 'reorder'; readonly proposal: Proposal }
  | { readonly type: 'command'; readonly command: 'START' | 'RESUME' };

export type Pending = Change & {
  readonly secondsLeft: number;
  readonly logId: number;
};

export interface VoiceState {
  readonly phase: 'idle' | 'interpreting' | 'answering' | 'applying';
  /** 마이크를 켜 둔 상태 */
  readonly listening: boolean;
  /** 지금 말소리가 들어오는 중 */
  readonly speaking: boolean;
  /** 답을 소리 내어 읽을지 · 지금 읽는 중인지 */
  readonly voiceOn: boolean;
  readonly talking: boolean;
  /** 마지막 음성 변환에 걸린 시간(초) */
  readonly sttSeconds: number | null;
  readonly messages: readonly Message[];
  readonly log: readonly LogEntry[];
  /** 승인을 기다리는 변경 */
  readonly pending: Pending | null;
  readonly order: OrderView | null;
  /** 주문을 읽지 못한 이유. 정상이면 빈 문자열 */
  readonly orderError: string;
}

export class VoiceLog {
  readonly initial: VoiceState = { phase: 'idle', messages: [], log: [], pending: null, order: null, orderError: '', sttSeconds: null, listening: false, speaking: false, voiceOn: true, talking: false };

  constructor(private readonly now: () => string) {}

  say(state: VoiceState, kind: Message['kind'], text: string): VoiceState {
    return { ...state, messages: [...state.messages, { id: state.messages.length + 1, time: this.now(), kind, text }] };
  }

  record(state: VoiceState, entry: Omit<LogEntry, 'id' | 'time'>): VoiceState {
    return { ...state, log: [...state.log, { ...entry, id: state.log.length + 1, time: this.now() }] };
  }

  resolve(state: VoiceState, id: number | undefined, result: Result): VoiceState {
    return { ...state, log: state.log.map((e) => (e.id === id ? { ...e, result } : e)) };
  }

  /** 해석 결과를 처리 로그에 적는 한 줄 */
  static describe({ intent, fruit, fruit2, position }: Interpretation): string {
    const args = [fruit && `fruit=${fruit}`, fruit2 && `fruit2=${fruit2}`, position && `position=${position}`].filter(Boolean).join(', ');
    return `${intent}(${args})`;
  }
}
