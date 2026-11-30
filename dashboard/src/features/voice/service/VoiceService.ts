import type { VoiceConfig } from '../../../config/env';
import { Store } from '../../../shared/lib/Store';
import { browserTimers, type Timers } from '../../../shared/rosbridge';
import { HttpClient } from '../../llm/api/HttpClient';
import { BrowserMicrophone, type Microphone } from '../audio/Microphone';
import { BrowserSpeaker, type Speaker } from '../audio/Speaker';
import type { Interpreter } from '../api/VoiceAiClient';
import type { Orders } from '../api/OrderClient';
import { answerQuery, REFUSALS, refuse } from '../domain/answer';
import { confirmation } from '../domain/confirm';
import { numberedList } from '../domain/labels';
import { currentOrder } from '../domain/progress';
import { propose, type Proposal } from '../domain/reorder';
import type { Answer, Interpretation, OrderView } from '../domain/types';
import { Announcer } from './Announcer';
import { ListeningSession } from './ListeningSession';
import { VoiceLog, type VoiceState } from './VoiceState';

const clock = () => new Date().toTimeString().slice(0, 8);

/** 말 한 마디의 처리 순서를 맡습니다: 해석 → 답하거나 확인 요청 → 승인되면 적용. */
export class VoiceService {
  readonly store: Store<VoiceState>;
  private readonly log: VoiceLog;
  private stopCountdown: () => void = () => undefined;
  private readonly listening: ListeningSession;
  private readonly announcer: Announcer;

  constructor(
    private readonly ai: Interpreter,
    private readonly orders: Orders,
    readonly settings: VoiceConfig,
    private readonly timers: Timers = browserTimers,
    now: () => string = clock,
    microphone: Microphone = new BrowserMicrophone(settings.activity),
    speaker: Speaker = new BrowserSpeaker(settings.speech),
  ) {
    this.log = new VoiceLog(now);
    this.store = new Store<VoiceState>({ ...this.log.initial, voiceOn: settings.speech.enabled });
    this.listening = new ListeningSession(microphone, ai, this.store, this.log, settings, timers, (text) => this.ask(text));
    this.announcer = new Announcer(speaker, this.store, timers, settings.speech.tailMs, (muted) => this.listening.setMuted(muted));
  }

  /** 화면의 주문 칸을 새로 읽습니다. */
  async refresh(): Promise<void> {
    try {
      const order = await this.readOrder();
      this.store.update((s) => ({ ...s, order, orderError: '' }));
    } catch (error) {
      this.store.update((s) => ({ ...s, order: null, orderError: HttpClient.describe(error) }));
    }
  }

  async ask(text: string): Promise<void> {
    const said = text.trim();
    const { phase, pending } = this.store.getSnapshot();
    if (!said || phase !== 'idle') return;
    this.store.update((s) => this.log.say(s, 'worker', said));
    const word = pending ? confirmation(said, this.settings) : null;
    if (word) return word === 'yes' ? this.confirm() : this.cancel();
    await this.interpret(said);
  }

  /** 마이크 버튼: 한 번 누르면 계속 듣고, 다시 누르면 끕니다. */
  async toggleListening(): Promise<void> {
    if (this.store.getSnapshot().listening) return this.listening.stop();
    await this.listening.start();
  }

  /** 마이크를 끄고 읽던 말도 멈춥니다. */
  stopListening(): void {
    this.listening.stop();
    this.announcer.cancel();
  }

  /** 답을 소리 내어 읽기 켜기·끄기 */
  setVoice(on: boolean): void {
    if (!on) this.announcer.cancel();
    this.store.update((s) => ({ ...s, voiceOn: on }));
  }

  /** 지금까지 들은 말의 처리가 끝나기를 기다립니다. */
  settled(): Promise<void> {
    return this.listening.settled();
  }

  /** 지금까지의 답을 다 읽기를 기다립니다. */
  spoken(): Promise<void> {
    return this.announcer.settled();
  }

  /** 확인을 기다리는 순서 변경을 적용합니다. */
  async confirm(): Promise<void> {
    const { pending, phase } = this.store.getSnapshot();
    if (!pending || phase !== 'idle') return;
    this.stopCountdown();
    this.store.update((s) => ({ ...s, phase: 'applying' }));
    try {
      const order = await this.orders.reorder(pending.proposal.orderId, pending.proposal.fruits, pending.proposal.base);
      this.close('적용', 'robot', `네, 순서를 바꿔 드렸습니다. 이제 ${numberedList(order.fruits)} 순서입니다.`);
      this.store.update((s) => ({ ...s, order }));
    } catch (error) {
      this.close('오류', 'error', `메인 서버: ${HttpClient.describe(error)}. 순서를 바꾸지 않았습니다. 그 사이 작업이 진행됐을 수 있으니 다시 요청해 주세요.`);
    }
  }

  cancel(reason = '알겠습니다. 바꾸지 않았습니다. 순서는 그대로 두겠습니다.'): void {
    const { pending, phase } = this.store.getSnapshot();
    if (!pending || phase !== 'idle') return;
    this.stopCountdown();
    this.close('취소', 'robot', reason);
  }

  private async interpret(said: string): Promise<void> {
    let intent = '해석 실패';
    let seconds: number | null = null;
    let server = 'AI 서버';
    this.store.update((s) => ({ ...s, phase: 'interpreting' }));
    try {
      const heard = await this.ai.interpret(said);
      intent = VoiceLog.describe(heard);
      seconds = heard.elapsed_s;
      server = '메인 서버';
      this.store.update((s) => ({ ...s, phase: 'answering' }));
      if (heard.intent === 'reorder') await this.requestReorder(heard, { said, intent, seconds });
      else this.reply(await this.answer(heard), { said, intent, seconds });
    } catch (error) {
      this.store.update((s) => this.log.record(this.log.say(s, 'error', `${server}: ${HttpClient.describe(error)}`), { said, intent, seconds, result: '오류' }));
    } finally {
      this.store.update((s) => ({ ...s, phase: 'idle' }));
    }
  }

  private async answer({ intent }: Interpretation): Promise<Answer> {
    if (intent === 'forbidden' || intent === 'unknown') return REFUSALS[intent];
    if (intent === 'reorder') return REFUSALS.unknown;
    const order = await this.readOrder();
    const failure = intent === 'stop_reason' && order?.state === 'FAILED' ? await this.orders.failureReason(order.id) : '';
    return answerQuery(intent, order, failure);
  }

  private async requestReorder(heard: Interpretation, entry: Entry): Promise<void> {
    if (this.store.getSnapshot().pending) return this.reply(refuse('먼저 여쭤본 변경에 "네" 또는 "아니"로 답해 주시겠어요?'), entry);
    const result = propose(await this.readOrder(), heard);
    if (!result.ok) return this.reply(refuse(result.reason), entry);
    this.wait(result.proposal, entry);
  }

  private wait(proposal: Proposal, entry: Entry): void {
    const question = `네, 순서를 ${numberedList(proposal.fruits)} 로 바꿔 드릴까요?`;
    this.store.update((s) => {
      const next = this.log.record(this.log.say(s, 'robot', question), { ...entry, result: '확인 대기' });
      return { ...next, pending: { proposal, secondsLeft: this.settings.confirmSeconds, logId: next.log.length } };
    });
    this.countdown();
  }

  /** 1초씩 줄이고, 답이 없으면 바꾸지 않습니다. */
  private countdown(): void {
    this.stopCountdown = this.timers.after(1000, () => {
      const { pending, phase, speaking, talking } = this.store.getSnapshot();
      if (!pending) return;
      // 말하는 중이거나 답을 읽는 중, 다른 말을 처리하는 동안에는 시간을 세지 않습니다.
      if (phase !== 'idle' || speaking || talking) return this.countdown();
      if (pending.secondsLeft <= 1) return this.cancel('말씀이 없으셔서 바꾸지 않았습니다.');
      this.store.update((s) => ({ ...s, pending: { ...pending, secondsLeft: pending.secondsLeft - 1 } }));
      this.countdown();
    });
  }

  private close(result: '적용' | '취소' | '오류', kind: 'robot' | 'error', text: string): void {
    this.store.update((s) => ({ ...this.log.resolve(this.log.say(s, kind, text), s.pending?.logId, result), pending: null, phase: 'idle' }));
  }

  private reply(answer: Answer, entry: Entry): void {
    this.store.update((s) => this.log.record(this.log.say(s, 'robot', answer.text), { ...entry, result: answer.answered ? '응답' : '안내만' }));
  }

  private async readOrder(): Promise<OrderView | null> {
    return currentOrder(await this.orders.list());
  }
}

interface Entry {
  readonly said: string;
  readonly intent: string;
  readonly seconds: number | null;
}
