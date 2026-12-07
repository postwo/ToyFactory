/** 소리 크기만 보고 말의 시작과 끝을 가립니다. 브라우저와 무관해 시험할 수 있습니다. */
export interface ActivityOptions {
  /** 이보다 작은 소리는 말로 보지 않습니다 (RMS, 0~1). */
  readonly minLevel: number;
  /** 주변 소음의 몇 배를 넘어야 말로 보는지 */
  readonly noiseRatio: number;
  /** 이만큼 이어져야 말로 인정합니다(ms). 짧은 잡음을 거릅니다. */
  readonly minSpeechMs: number;
  /** 말한 뒤 이만큼 조용하면 끝으로 봅니다(ms). */
  readonly silenceMs: number;
  /** 한 번에 받는 말의 최대 길이(ms) */
  readonly maxMs: number;
}

export type ActivityEvent = 'start' | 'end' | null;

export class VoiceActivity {
  private floor = 0;
  private loudSince: number | null = null;
  private quietSince: number | null = null;
  private startedAt: number | null = null;

  constructor(private readonly options: ActivityOptions) {}

  get speaking(): boolean {
    return this.startedAt !== null;
  }

  /** 듣던 말을 버립니다. 주변 소음 크기는 그대로 둡니다. */
  reset(): void {
    this.startedAt = this.loudSince = this.quietSince = null;
  }

  push(level: number, now: number): ActivityEvent {
    const loud = level > Math.max(this.options.minLevel, this.floor * this.options.noiseRatio);
    if (this.startedAt === null) return this.waitForSpeech(level, loud, now);

    this.quietSince = loud ? null : this.quietSince ?? now;
    const silent = this.quietSince !== null && now - this.quietSince >= this.options.silenceMs;
    if (!silent && now - this.startedAt < this.options.maxMs) return null;
    this.startedAt = this.loudSince = this.quietSince = null;
    return 'end';
  }

  private waitForSpeech(level: number, loud: boolean, now: number): ActivityEvent {
    if (!loud) {
      this.loudSince = null;
      // 조용할 때의 크기를 천천히 따라갑니다.
      this.floor = this.floor * 0.95 + level * 0.05;
      return null;
    }
    this.loudSince ??= now;
    if (now - this.loudSince < this.options.minSpeechMs) return null;
    this.startedAt = this.loudSince;
    return 'start';
  }
}
