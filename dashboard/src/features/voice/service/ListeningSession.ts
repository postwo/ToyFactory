/** 마이크를 켜 둔 동안의 일: 말을 글자로 바꾸고, 부른 말만 골라 차례대로 처리합니다. */
import type { VoiceConfig } from '../../../config/env';
import type { Store } from '../../../shared/lib/Store';
import type { Timers } from '../../../shared/rosbridge';
import { HttpClient } from '../../llm/api/HttpClient';
import type { Interpreter } from '../api/VoiceAiClient';
import type { Microphone, MicrophoneSession } from '../audio/Microphone';
import { parseInterrupt } from '../domain/command';
import { confirmation } from '../domain/confirm';
import { ASSISTANT_NAME } from '../domain/labels';
import { addressed } from '../domain/wake';
import type { VoiceLog, VoiceState } from './VoiceState';

/** 동시에 글자로 바꾸는 말의 수. 넘으면 버립니다. */
const MAX_TRANSCRIBING = 3;

export class ListeningSession {
  private mic: MicrophoneSession | null = null;
  private muted = false;
  /** 답을 읽는 중 (끼어들기를 켠 경우: 마이크는 열어 두고 멈추라는 말만 받습니다) */
  private reading = false;
  private opening = false;
  private queue: Promise<void> = Promise.resolve();
  private transcribing = 0;
  private stopIdle: () => void = () => undefined;
  private stopFollowUp: (() => void) | null = null;
  /** 답을 다 읽은 뒤에 이름 없이 이어 말할 시간을 열지 */
  private replied = false;

  constructor(
    private readonly microphone: Microphone,
    private readonly ai: Interpreter,
    private readonly store: Store<VoiceState>,
    private readonly log: VoiceLog,
    private readonly settings: VoiceConfig,
    private readonly timers: Timers,
    private readonly ask: (text: string) => Promise<void>,
    /** 비상 정지·정지면 바로 처리하고 true */
    private readonly urgent: (text: string) => Promise<boolean>,
    /** 읽던 답만 멈춥니다. */
    private readonly hush: () => void,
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

  /** 답을 읽는 동안에는 듣지 않거나(끼어들기 끔), 멈추라는 말만 받습니다. */
  setMuted(muted: boolean): void {
    if (this.settings.bargeIn) {
      this.reading = muted;
      // 읽기 시작·끝에 걸친 녹음은 스피커 소리가 섞여 있어 버립니다.
      this.mic?.setMuted(true);
      this.mic?.setMuted(false);
    } else {
      this.muted = muted;
      this.mic?.setMuted(muted);
    }
    if (muted || !this.mic) return;
    this.armIdle();
    if (this.replied) this.openFollowUp();
  }

  /** 지금까지 받은 말의 처리가 끝나기를 기다립니다. */
  settled(): Promise<void> {
    return this.queue;
  }

  /** 글자 변환은 바로 시작해, 앞말을 처리하는 중에도 정지 명령은 먼저 실행합니다. */
  private enqueue(audio: Blob): void {
    if (!this.mic || this.transcribing >= MAX_TRANSCRIBING) return;
    this.transcribing += 1;
    const interrupting = this.reading;
    const heard = this.transcribe(audio).then(async (text) => {
      if (!text || !this.mic) return null;
      if (interrupting) {
        await this.interrupt(text);
        return null;
      }
      this.armIdle();
      return (await this.mayStop(text)) ? null : text;
    }).finally(() => {
      this.transcribing -= 1;
    });
    this.queue = this.queue.then(async () => {
      const text = await heard;
      if (text !== null && this.mic) await this.dispatch(text);
    });
  }

  /** 말이 아닌 소리거나 실패하면 빈 문자열 */
  private async transcribe(audio: Blob): Promise<string> {
    try {
      const heard = await this.ai.transcribe(audio);
      this.store.update((s) => ({ ...s, sttSeconds: heard.elapsed_s }));
      return heard.text;
    } catch (error) {
      this.tell('error', `음성 인식: ${HttpClient.describe(error)}`);
      return '';
    }
  }

  /** 정지 명령은 설정에 따라 이름 없이도 받습니다. */
  private async mayStop(text: string): Promise<boolean> {
    if (this.settings.requireName && this.settings.stopNeedsName && !this.address(text).called) return false;
    return this.urgent(text);
  }

  /** 읽는 중에 들린 말. 멈추라는 말이 아니면 (대부분 스피커 소리라) 기록 없이 버립니다. */
  private async interrupt(text: string): Promise<void> {
    const kind = parseInterrupt(this.address(text).rest, this.settings.control, this.settings.hush);
    if (kind === 'hush') this.hush();
    else if (kind === 'stop') await this.mayStop(text);
  }

  private address(text: string) {
    return addressed(text, [ASSISTANT_NAME, ...this.settings.nameAliases]);
  }

  private async dispatch(text: string): Promise<void> {
    const { called, rest } = this.address(text);
    const { pending } = this.store.getSnapshot();
    const word = pending ? confirmation(rest, this.settings) : null;
    // 로봇이 움직이는 확인은 소음이 "네"로 들려도 넘어가지 않게 이름까지 요구합니다.
    if (pending?.type === 'command' && word === 'yes' && !called && this.settings.motionNeedsName) {
      return this.tell('ignored', `"${text}" (로봇이 움직이는 확인은 "${ASSISTANT_NAME}, ${this.settings.yes[0]}"라고 해 주세요)`);
    }
    const answering = word !== null;
    const following = this.stopFollowUp !== null;
    if (this.settings.requireName && !called && !answering && !following) {
      return this.tell('ignored', `"${text}" (이름을 부르지 않아 넘김)`);
    }
    this.endFollowUp();
    if (called && !rest) {
      this.openFollowUp();
      return this.tell('robot', '네, 말씀하세요.');
    }
    await this.ask(rest);
    if (!this.settings.followUpAfterReply) return;
    // 읽는 중이면 다 읽은 뒤(마이크를 다시 열 때)부터 셉니다.
    this.replied = true;
    if (!this.muted && !this.reading) this.openFollowUp();
  }

  /** 잠시 동안은 이름을 부르지 않아도 받습니다. */
  private openFollowUp(): void {
    this.endFollowUp();
    this.stopFollowUp = this.timers.after(this.settings.followUpSeconds * 1000, () => {
      this.stopFollowUp = null;
    });
  }

  /** 한동안 알아들은 말이 없으면 마이크를 끕니다. */
  private armIdle(): void {
    this.stopIdle();
    this.stopIdle = this.timers.after(this.settings.idleStopSeconds * 1000, () => {
      this.stop();
      this.tell('robot', '한동안 말씀이 없으셔서 마이크를 잠시 껐어요.');
    });
  }

  private endFollowUp(): void {
    this.replied = false;
    this.stopFollowUp?.();
    this.stopFollowUp = null;
  }

  private tell(kind: 'robot' | 'error' | 'ignored', text: string): void {
    this.store.update((s) => this.log.say(s, kind, text));
  }
}
