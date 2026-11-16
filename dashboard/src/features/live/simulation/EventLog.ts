import { formatClock } from '../../../shared/lib/math';
import type { StateCode, VoiceCode } from '../domain/vocabulary';

export interface StateEvent {
  readonly id: number;
  readonly clock: string;
  readonly from: StateCode;
  readonly to: StateCode;
  readonly cause: string;
  readonly voice: VoiceCode | null;
  readonly note: string | null;
}

export interface EventInput {
  readonly time: number;
  readonly from: StateCode;
  readonly to: StateCode;
  readonly cause: string;
  readonly voice?: VoiceCode;
  readonly note?: string;
}

/** /state_event 기록과 지금 나오고 있는 /voice_event 를 함께 관리합니다. */
export class EventLog {
  static readonly CAPACITY = 30;
  static readonly VOICE_HOLD_SECONDS = 6;

  private items: readonly StateEvent[] = [];
  private sequence = 0;
  private currentVoice: VoiceCode | null = null;
  private voiceStartedAt = -99;

  get events(): readonly StateEvent[] {
    return this.items;
  }

  get voice(): VoiceCode | null {
    return this.currentVoice;
  }

  get voiceAt(): number {
    return this.voiceStartedAt;
  }

  record(input: EventInput): void {
    this.sequence += 1;
    const event: StateEvent = {
      id: this.sequence, clock: formatClock(input.time), from: input.from, to: input.to,
      cause: input.cause, voice: input.voice ?? null, note: input.note ?? null,
    };
    this.items = [event, ...this.items].slice(0, EventLog.CAPACITY);
    if (input.voice) {
      this.currentVoice = input.voice;
      this.voiceStartedAt = input.time;
    }
  }

  /** 안내가 충분히 나왔으면 끕니다. sticky 면 상황이 이어지는 동안 유지합니다. */
  expireVoice(time: number, sticky: boolean): void {
    if (this.currentVoice && !sticky && time - this.voiceStartedAt > EventLog.VOICE_HOLD_SECONDS) {
      this.currentVoice = null;
    }
  }
}
