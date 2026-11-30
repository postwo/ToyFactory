/** 마이크를 켜 둔 동안의 일: 말을 글자로 바꾸고, 부른 말만 골라 차례대로 처리합니다. */
import type { VoiceConfig } from '../../../config/env';
import type { Store } from '../../../shared/lib/Store';
import type { Timers } from '../../../shared/rosbridge';
import { HttpClient } from '../../llm/api/HttpClient';
import type { Interpreter } from '../api/VoiceAiClient';
import type { Microphone, MicrophoneSession } from '../audio/Microphone';
import { confirmation } from '../domain/confirm';
import { ASSISTANT_NAME } from '../domain/labels';
import { addressed } from '../domain/wake';
import type { VoiceLog, VoiceState } from './VoiceState';

/** 처리 중에 쌓아 두는 말의 수. 넘으면 버립니다. */
const MAX_WAITING = 2;

export class ListeningSession {
  private mic: MicrophoneSession | null = null;
  private muted = false;
  private opening = false;
  private queue: Promise<void> = Promise.resolve();
  private waiting = 0;
  private stopIdle: () => void = () => undefined;
  private stopFollowUp: (() => void) | null = null;

  constructor(
    private readonly microphone: Microphone,
    private readonly ai: Interpreter,
    private readonly store: Store<VoiceState>,
    private readonly log: VoiceLog,
    private readonly settings: VoiceConfig,
    private readonly timers: Timers,
    private readonly ask: (text: string) => Promise<void>,
  ) {}

  async start(): Promise<void> {
    if (this.mic || this.opening) return;
    this.opening = true;
    try {
      this.mic = await this.microphone.open({
        onSpeaking: (speaking) => this.store.update((s) => ({ ...s, speaking })),
        onUtterance: (audio) => this.enqueue(audio),
      });
      this.mic.setMuted(this.muted);
      this.store.update((s) => ({ ...s, listening: true }));
      this.armIdle();
    } catch (error) {
      this.tell('error', `마이크: ${error instanceof Error ? error.message : String(error)}`);
    } finally {
      this.opening = false;
    }
  }

  stop(): void {
    if (!this.mic) return;
    this.mic.close();
    this.mic = null;
    this.stopIdle();
    this.endFollowUp();
    this.store.update((s) => ({ ...s, listening: false, speaking: false }));
  }

  /** 답을 읽는 동안에는 듣지 않습니다. */
  setMuted(muted: boolean): void {
    this.muted = muted;
    this.mic?.setMuted(muted);
    if (!muted && this.mic) this.armIdle();
  }

  /** 지금까지 받은 말의 처리가 끝나기를 기다립니다. */
  settled(): Promise<void> {
    return this.queue;
  }

  private enqueue(audio: Blob): void {
    if (this.waiting >= MAX_WAITING) return;
    this.waiting += 1;
    this.queue = this.queue.then(() => this.handle(audio)).finally(() => {
      this.waiting -= 1;
    });
  }

  private async handle(audio: Blob): Promise<void> {
    if (!this.mic) return;
    let text: string;
    try {
      const heard = await this.ai.transcribe(audio);
      this.store.update((s) => ({ ...s, sttSeconds: heard.elapsed_s }));
      text = heard.text;
    } catch (error) {
      return this.tell('error', `음성 인식: ${HttpClient.describe(error)}`);
    }
    // 말이 아닌 소리는 조용히 넘깁니다.
    if (!text || !this.mic) return;
    this.armIdle();
    await this.dispatch(text);
  }

  private async dispatch(text: string): Promise<void> {
    const { called, rest } = addressed(text, [ASSISTANT_NAME, ...this.settings.nameAliases]);
    const answering = this.store.getSnapshot().pending !== null && confirmation(rest, this.settings) !== null;
    const following = this.stopFollowUp !== null;
    if (this.settings.requireName && !called && !answering && !following) {
      return this.tell('ignored', `"${text}" (이름을 부르지 않아 넘김)`);
    }
    this.endFollowUp();
    if (called && !rest) {
      this.stopFollowUp = this.timers.after(this.settings.followUpSeconds * 1000, () => {
        this.stopFollowUp = null;
      });
      return this.tell('robot', '네, 말씀하세요.');
    }
    await this.ask(rest);
  }

  /** 한동안 알아들은 말이 없으면 마이크를 끕니다. */
  private armIdle(): void {
    this.stopIdle();
    this.stopIdle = this.timers.after(this.settings.idleStopSeconds * 1000, () => {
      this.stop();
      this.tell('robot', '한동안 말씀이 없으셔서 마이크를 껐습니다.');
    });
  }

  private endFollowUp(): void {
    this.stopFollowUp?.();
    this.stopFollowUp = null;
  }

  private tell(kind: 'robot' | 'error' | 'ignored', text: string): void {
    this.store.update((s) => this.log.say(s, kind, text));
  }
}
