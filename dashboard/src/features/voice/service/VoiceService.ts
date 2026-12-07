import type { VoiceConfig } from '../../../config/env';
import { SessionSaved, type KeyValueStorage } from '../../../shared/lib/SessionSaved';
import { Store } from '../../../shared/lib/Store';
import { browserTimers, type Timers } from '../../../shared/rosbridge';
import { HttpClient } from '../../llm/api/HttpClient';
import { BrowserMicrophone, type Microphone } from '../audio/Microphone';
import { BrowserSpeaker, type Speaker } from '../audio/Speaker';
import type { Information, Interpreter } from '../api/VoiceAiClient';
import type { Orders } from '../api/OrderClient';
import type { RobotControl } from '../api/RobotControl';
import { parseCommand, type VoiceCommand } from '../domain/command';
import { answerCard, answerQuery, NO_CARD, REFUSALS, refuse } from '../domain/answer';
import { confirmation } from '../domain/confirm';
import { wantsBrief } from '../domain/analysisReport';
import { answerSchedule, answerWeather } from '../domain/daily';
import { ASSISTANT_NAME, fruitList } from '../domain/labels';
import { currentOrder } from '../domain/progress';
import { answerKitbox } from '../domain/kitbox';
import { propose } from '../domain/reorder';
import type { Answer, Interpretation, OrderView, Turn } from '../domain/types';
import { addressed } from '../domain/wake';
import { AnalysisReporter, type RunSource } from './AnalysisReporter';
import { Announcer } from './Announcer';
import { ListeningSession } from './ListeningSession';
import { VoiceLog, type Change, type Message, type VoiceState } from './VoiceState';

const clock = () => new Date().toTimeString().slice(0, 8);
const NO_RUNS: RunSource = { listRuns: async () => [], getRun: () => Promise.reject(new Error('없음')), analyzeRun: async () => undefined };
/** 새로고침 뒤에 되살릴 말의 수 */
const KEPT_MESSAGES = 200;
const MOTION_NAMES = { START: '시작', RESUME: '재개' } as const;

/** 말 한 마디의 처리 순서를 맡습니다: 정지 명령 → 바로 실행 / 그 밖 → 해석 → 답하거나 확인 요청 → 승인되면 적용. */
export class VoiceService {
  readonly store: Store<VoiceState>;
  private readonly log: VoiceLog;
  private stopCountdown: () => void = () => undefined;
  private readonly listening: ListeningSession;
  private readonly announcer: Announcer;
  private readonly analysis: AnalysisReporter;

  constructor(
    private readonly ai: Interpreter & Information,
    private readonly orders: Orders,
    private readonly robot: RobotControl,
    readonly settings: VoiceConfig,
    private readonly timers: Timers = browserTimers,
    now: () => string = clock,
    microphone: Microphone = new BrowserMicrophone(settings.activity),
    speaker: Speaker = new BrowserSpeaker(settings.speech),
    runs: RunSource = NO_RUNS,
    /** 있으면 새로고침 전의 대화를 이어 보여 줍니다. 승인 대기는 안전을 위해 되살리지 않습니다. */
    storage?: KeyValueStorage,
  ) {
    this.log = new VoiceLog(now);
    const saved = storage ? new SessionSaved<readonly Message[]>(storage, 'talk') : null;
    // 번호는 목록의 길이로 매기므로 되살릴 때 다시 매깁니다.
    const before = (saved?.load(Array.isArray) ?? []).map((message, index) => ({ ...message, id: index + 1 }));
    this.store = new Store<VoiceState>({ ...this.log.initial, messages: before, voiceOn: settings.speech.enabled });
    if (saved) {
      let written = this.store.getSnapshot().messages;
      this.store.subscribe(() => {
        const { messages } = this.store.getSnapshot();
        if (messages === written) return;
        written = messages;
        saved.save(messages.slice(-KEPT_MESSAGES));
      });
    }
    this.listening = new ListeningSession(microphone, ai, this.store, this.log, settings, timers, (text) => this.ask(text), (text) => this.urgent(text), () => this.hush());
    this.announcer = new Announcer(speaker, this.store, timers, settings.speech.tailMs, (muted) => this.listening.setMuted(muted));
    this.analysis = new AnalysisReporter(runs, timers, settings.analysis,
      (text) => this.store.update((state) => this.log.say(state, 'robot', text)));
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
    if (!said || (await this.urgent(said))) return;
    const { phase, pending } = this.store.getSnapshot();
    if (phase !== 'idle') return;
    this.store.update((s) => this.log.say(s, 'worker', said));
    const word = pending ? confirmation(said, this.settings) : null;
    if (word) return word === 'yes' ? this.confirm() : this.cancel();
    const command = this.command(said);
    if (command === 'start' || command === 'resume') return this.requestMotion(command, said);
    await this.interpret(said);
  }

  /**
   * 비상 정지·정지는 확인 없이, 다른 처리를 기다리지 않고 바로 실행합니다.
   * 처리했으면 true.
   */
  async urgent(text: string): Promise<boolean> {
    const command = this.command(text);
    if (command !== 'estop' && command !== 'pause') return false;
    this.announcer.cancel();
    this.store.update((s) => this.log.say(s, 'worker', text.trim()));
    const entry = { said: text.trim(), intent: `${command}()`, seconds: null };
    if (command === 'pause') this.pause(entry);
    else await this.emergencyStop(entry);
    return true;
  }

  /** 이름을 뺀 나머지가 버튼 명령인지 */
  private command(text: string): VoiceCommand | null {
    return parseCommand(addressed(text, [ASSISTANT_NAME, ...this.settings.nameAliases]).rest, this.settings.control);
  }

  private async emergencyStop(entry: Entry): Promise<void> {
    // 기다리던 시작·순서 변경은 버립니다.
    this.drop('비상 정지라서 기다리던 일은 취소했어요.');
    const failure = await this.robot.emergencyStop();
    if (failure) this.fail(`비상 정지를 보내지 못했어요. 지금 바로 물리 비상 정지 버튼을 눌러 주세요. (${failure})`, entry);
    else this.reply({ text: '네, 바로 비상 정지를 걸었어요. 해제는 화면 버튼으로 해 주세요.', answered: true }, entry);
  }

  private pause(entry: Entry): void {
    this.drop('정지 요청이 있어서 기다리던 일은 취소했어요.');
    if (this.robot.button() !== 'PAUSE') return this.reply(refuse('지금은 정지할 작업이 없어요. 위급하면 "비상정지"라고 말씀해 주세요.'), entry);
    if (!this.robot.send('PAUSE')) return this.fail('연결이 안 돼서 정지 명령을 보내지 못했어요. 위급하면 물리 비상 정지 버튼을 눌러 주세요.', entry);
    this.reply({ text: '네, 정지 명령을 보냈어요.', answered: true }, entry);
  }

  /** 로봇이 움직이는 명령은 확인을 받습니다. */
  private requestMotion(command: 'start' | 'resume', said: string): void {
    const entry = { said, intent: `${command}()`, seconds: null };
    const button = this.robot.button();
    if (this.store.getSnapshot().pending) return this.reply(refuse('먼저 여쭤본 것부터 답해 주시겠어요?'), entry);
    if (button === 'RESET') return this.reply(refuse('지금은 비상 정지 중이에요. 화면에서 원인을 확인하고 리셋해 주세요.'), entry);
    // 멈춘 상태에서 "시작해"는 재개를 뜻합니다.
    const motion = button === 'RESUME' ? 'RESUME' : button === 'START' && command === 'start' ? 'START' : null;
    if (!motion) return this.reply(refuse(`지금은 ${command === 'start' ? '시작' : '재개'}할 수 있는 상태가 아니에요.`), entry);
    const how = this.settings.motionNeedsName ? `괜찮으시면 "${ASSISTANT_NAME}, ${this.settings.yes[0]}"라고 말씀해 주세요.` : '';
    this.wait({ type: 'command', command: motion }, `네, 작업을 ${MOTION_NAMES[motion]}할까요? 로봇이 움직이니까 주변을 먼저 확인해 주세요. ${how}`.trim(), entry);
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

  /** 읽던 답만 멈춥니다. 마이크와 로봇은 그대로입니다. */
  hush(): void {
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

  /** 확인을 기다리는 변경을 적용합니다. */
  async confirm(): Promise<void> {
    const { pending, phase } = this.store.getSnapshot();
    if (!pending || phase !== 'idle') return;
    this.stopCountdown();
    if (pending.type === 'command') return this.runMotion(pending.command);
    this.store.update((s) => ({ ...s, phase: 'applying' }));
    try {
      const order = await this.orders.reorder(pending.proposal.orderId, pending.proposal.fruits, pending.proposal.base);
      this.close('적용', 'robot', `네, 바꿔 드렸어요. 이제 ${fruitList(order.fruits)} 순서로 조립할게요.`);
      this.store.update((s) => ({ ...s, order }));
    } catch (error) {
      this.close('오류', 'error', `메인 서버: ${HttpClient.describe(error)}. 순서를 바꾸지 못했어요. 그 사이 작업이 진행됐을 수 있으니 다시 말씀해 주세요.`);
    }
  }

  private runMotion(command: 'START' | 'RESUME'): void {
    const name = MOTION_NAMES[command];
    // 기다리는 사이 상태가 바뀌었으면 보내지 않습니다.
    if (this.robot.button() !== command) return this.close('취소', 'robot', `그 사이 상태가 바뀌어서 ${name}하지 않았어요.`);
    if (!this.robot.send(command)) return this.close('오류', 'error', `연결이 안 돼서 ${name} 명령을 보내지 못했어요.`);
    this.close('적용', 'robot', `네, ${name} 명령을 보냈어요. 로봇이 확인해 주기를 기다릴게요.`);
  }

  cancel(reason = '알겠어요. 그대로 둘게요.'): void {
    const { pending, phase } = this.store.getSnapshot();
    if (!pending || phase !== 'idle') return;
    this.stopCountdown();
    this.close('취소', 'robot', reason);
  }

  /** 처리 중이어도 기다리던 변경을 버립니다. */
  private drop(reason: string): void {
    if (!this.store.getSnapshot().pending) return;
    this.stopCountdown();
    this.store.update((s) => ({ ...this.log.resolve(this.log.say(s, 'robot', reason), s.pending?.logId, '취소'), pending: null }));
  }

  private async interpret(said: string): Promise<void> {
    let intent = '해석 실패';
    let seconds: number | null = null;
    let server = 'AI 서버';
    this.store.update((s) => ({ ...s, phase: 'interpreting' }));
    try {
      const heard = await this.ai.interpret(said, this.history());
      intent = VoiceLog.describe(heard);
      seconds = heard.elapsed_s;
      server = ['weather', 'schedule', 'analysis'].includes(heard.intent) ? 'AI 서버' : '메인 서버';
      this.store.update((s) => ({ ...s, phase: 'answering' }));
      if (heard.intent === 'reorder') await this.requestReorder(heard, { said, intent, seconds });
      else if (heard.intent === 'chat' && heard.reply) this.reply({ text: heard.reply, answered: true }, { said, intent, seconds });
      else this.reply(await this.answer(heard, said), { said, intent, seconds });
    } catch (error) {
      this.store.update((s) => this.log.record(this.log.say(s, 'error', `${server}: ${HttpClient.describe(error)}`), { said, intent, seconds, result: '오류' }));
    } finally {
      this.store.update((s) => ({ ...s, phase: 'idle' }));
    }
  }

  /** 방금 한 말을 뺀 최근 대화 */
  private history(): Turn[] {
    if (this.settings.historyTurns <= 0) return [];
    return this.store.getSnapshot().messages
      .filter((m) => m.kind === 'worker' || m.kind === 'robot')
      .slice(0, -1)
      .slice(-this.settings.historyTurns)
      .map((m) => ({ role: m.kind === 'worker' ? 'user' as const : 'assistant' as const, text: m.text }));
  }

  private async answer({ intent, day = 'today', place, place_ko: label }: Interpretation, said: string): Promise<Answer> {
    if (intent === 'weather') return answerWeather(await this.ai.weather(day, place, label));
    if (intent === 'schedule') return answerSchedule(await this.ai.schedule(day));
    if (intent === 'analysis') return this.analysis.report(wantsBrief(said));
    if (intent === 'forbidden' || intent === 'unknown') return REFUSALS[intent];
    if (intent === 'reorder' || intent === 'chat') return REFUSALS.unknown;
    if (intent === 'order') return this.answerOrder();
    if (intent === 'kitbox') return answerKitbox(this.robot.kitbox());
    const order = await this.readOrder();
    const failure = intent === 'stop_reason' && order?.state === 'FAILED' ? await this.orders.failureReason(order.id) : '';
    const reply = answerQuery(intent, order, failure);
    // 진행 상태를 물으면 화면의 공정 상태도 함께 알려 줍니다.
    return intent === 'status' ? { ...reply, text: `공정 화면은 지금 ${this.robot.summary()} 상태예요. ${reply.text}` } : reply;
  }

  /**
   * 꽂는 순서. 진행 중인 메인 서버 주문(mock)이 있으면 그 순서, 없으면 화면이 받은 카드의 순서입니다.
   * 실물 공정은 주문을 만들지 않아 카드가 기준입니다.
   */
  private async answerOrder(): Promise<Answer> {
    const line = this.robot.cardLine();
    if (!line) {
      const order = await this.readOrder();
      return order ? answerQuery('order', order) : { text: NO_CARD, answered: true };
    }
    const order = await this.readOrder().catch(() => null);
    return order?.state === 'RUNNING' || order?.state === 'PAUSED' ? answerQuery('order', order) : answerCard(line);
  }

  private async requestReorder(heard: Interpretation, entry: Entry): Promise<void> {
    if (this.store.getSnapshot().pending) return this.reply(refuse('먼저 여쭤본 것부터 "네"나 "아니"로 답해 주시겠어요?'), entry);
    const result = propose(await this.readOrder(), heard);
    if (!result.ok) return this.reply(refuse(result.reason), entry);
    this.wait({ type: 'reorder', proposal: result.proposal }, `네, ${fruitList(result.proposal.fruits)} 순서로 바꿔 드릴까요?`, entry);
  }

  private wait(change: Change, question: string, entry: Entry): void {
    this.store.update((s) => {
      const next = this.log.record(this.log.say(s, 'robot', question), { ...entry, result: '확인 대기' });
      return { ...next, pending: { ...change, secondsLeft: this.settings.confirmSeconds, logId: next.log.length } };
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
      if (pending.secondsLeft <= 1) return this.cancel('말씀이 없으셔서 그대로 둘게요.');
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

  private fail(text: string, entry: Entry): void {
    this.store.update((s) => this.log.record(this.log.say(s, 'error', text), { ...entry, result: '오류' }));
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
