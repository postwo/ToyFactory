/** 새로 생긴 답을 차례대로 읽고, 읽는 동안 마이크를 닫게 합니다. */
import type { Store } from '../../../shared/lib/Store';
import type { Timers } from '../../../shared/rosbridge';
import type { Speaker } from '../audio/Speaker';
import { spokenText } from '../domain/spokenText';
import type { VoiceState } from './VoiceState';

export class Announcer {
  private lastId = 0;
  private waiting = 0;
  private generation = 0;
  private queue: Promise<void> = Promise.resolve();

  constructor(
    private readonly speaker: Speaker,
    private readonly store: Store<VoiceState>,
    private readonly timers: Timers,
    /** 스피커 소리가 마이크에 남지 않도록 다 읽은 뒤 기다리는 시간(ms) */
    private readonly tailMs: number,
    private readonly mute: (muted: boolean) => void,
  ) {
    // 되살린 지난 대화는 다시 읽지 않습니다.
    this.lastId = store.getSnapshot().messages.at(-1)?.id ?? 0;
    store.subscribe(() => this.pickUp());
  }

  /** 읽던 것과 읽을 것을 모두 버립니다. */
  cancel(): void {
    if (this.waiting === 0) return;
    this.generation += 1;
    this.waiting = 0;
    this.queue = Promise.resolve();
    this.speaker.cancel();
    this.setTalking(false);
  }

  /** 지금까지의 답을 다 읽기를 기다립니다. */
  settled(): Promise<void> {
    return this.queue;
  }

  private pickUp(): void {
    const { messages, voiceOn } = this.store.getSnapshot();
    const fresh = messages.filter((m) => m.id > this.lastId);
    if (fresh.length === 0) return;
    this.lastId = fresh[fresh.length - 1].id;
    if (!voiceOn || !this.speaker.available) return;
    fresh.filter((m) => m.kind === 'robot').forEach((m) => this.say(m.text));
  }

  private say(text: string): void {
    const generation = this.generation;
    this.waiting += 1;
    if (this.waiting === 1) this.setTalking(true);
    this.queue = this.queue.then(async () => {
      if (generation !== this.generation) return;
      await this.speaker.speak(spokenText(text));
      if (generation !== this.generation) return;
      this.waiting -= 1;
      if (this.waiting === 0) this.timers.after(this.tailMs, () => this.waiting === 0 && this.setTalking(false));
    });
  }

  private setTalking(talking: boolean): void {
    this.mute(talking);
    this.store.update((s) => ({ ...s, talking }));
  }
}
