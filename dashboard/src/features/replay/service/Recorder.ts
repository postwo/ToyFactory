import { systemClock, type Clock } from '../../../shared/lib/clock';
import { Store } from '../../../shared/lib/Store';
import { browserTimers, type Timers, type TopicSource } from '../../../shared/rosbridge';
import {
  EVENT_TEXT, MARK_TEXT, parseCardMessage, toStateMessage, type ProcessEvent, type ProcessStore,
} from '../../process';
import type { RecordedMessage, RecordTopic, RunMeta, RunResult } from '../domain/recording';
import type { RunStore } from './RunStore';

export const FLUSH_MS = 3000;

export interface RecorderStatus {
  readonly recording: boolean;
  /** 재현 화면을 보는 동안 true */
  readonly paused: boolean;
  /** 마지막 저장 실패 이유 */
  readonly error: string | null;
}

export interface RecorderDependencies {
  /** 실시간 신호의 통로 */
  readonly source: TopicSource;
  readonly process: ProcessStore;
  /** 사건 토픽(topic.stateTopic)은 여기에 넣지 않습니다. 사건은 공정 저장소에서 받습니다. */
  readonly topics: readonly RecordTopic[];
  readonly stateTopic: string;
  readonly cardTopic: string;
  readonly store: RunStore;
  readonly clock?: Clock;
  readonly timers?: Timers;
}

/** 실시간 신호를 실행(START ~ 완료·비상 정지) 단위로 몇 초마다 나눠 저장합니다. */
export class Recorder {
  readonly status = new Store<RecorderStatus>({ recording: false, paused: false, error: null });

  private readonly clock: Clock;
  private readonly timers: Timers;
  private readonly lastSaved = new Map<string, number>();
  private cleanups: Array<() => void> = [];
  private run: RunMeta | null = null;
  private buffer: RecordedMessage[] = [];
  private seq = 0;
  private lastCard: unknown = null;
  private writing: Promise<void> = Promise.resolve();

  constructor(private readonly deps: RecorderDependencies) {
    this.clock = deps.clock ?? systemClock;
    this.timers = deps.timers ?? browserTimers;
  }

  /** 첫 사건을 놓치지 않으려면 공정 서비스보다 먼저 시작합니다. */
  start(): void {
    if (this.cleanups.length) return;
    this.cleanups = [
      ...this.deps.topics.map((spec) => this.deps.source.subscribe(
        { topic: spec.topic, type: spec.type, throttleMs: spec.minIntervalMs },
        (message) => this.receive(spec, message),
      )),
      this.deps.process.onEvent((event) => this.onEvent(event)),
      this.timers.every(FLUSH_MS, () => void this.flush()),
    ];
  }

  stop(): void {
    this.cleanups.forEach((cleanup) => cleanup());
    this.cleanups = [];
    void this.flush();
  }

  setPaused(paused: boolean): void {
    if (paused && this.run) this.run = { ...this.run, gaps: true };
    this.status.update((previous) => ({ ...previous, paused }));
  }

  /** 모아 둔 것을 저장합니다. 저장이 끝나면 풀립니다. */
  flush(): Promise<void> {
    if (!this.run) return this.writing;
    // 진행 중인 실행의 길이는 마지막으로 저장하는 시각까지입니다.
    if (this.run.result === 'running' && !this.status.getSnapshot().paused) {
      this.run = { ...this.run, endedAt: Math.max(this.run.endedAt, this.clock.now()) };
    }
    const run = this.run;
    const messages = this.buffer;
    const seq = this.seq;
    this.buffer = [];
    if (messages.length) this.seq += 1;
    // 앞의 저장이 끝난 뒤에 이어서 씁니다.
    this.writing = this.writing.then(async () => {
      try {
        if (messages.length) await this.deps.store.appendChunk(run.id, seq, messages);
        await this.deps.store.saveRun(run);
        this.report(null);
      } catch (error) {
        this.report(error instanceof Error ? error.message : String(error));
      }
    });
    return this.writing;
  }

  private receive(spec: RecordTopic, message: unknown): void {
    const isCard = spec.topic === this.deps.cardTopic;
    if (isCard) this.lastCard = message;
    if (!this.run || this.status.getSnapshot().paused) return;
    const t = this.clock.now();
    const last = this.lastSaved.get(spec.topic);
    if (last !== undefined && t - last < spec.minIntervalMs) return;
    this.lastSaved.set(spec.topic, t);
    const cardId = isCard ? parseCardMessage(message) : null;
    if (cardId) this.run = { ...this.run, cardId };
    this.buffer.push({ t, topic: spec.topic, msg: spec.timeOnly ? {} : message });
  }

  private onEvent(event: ProcessEvent): void {
    const { process } = this.deps.process.snapshot.getSnapshot();
    const paused = this.status.getSnapshot().paused;
    const started = event.code === 'OPERATOR_START' && process.startedAt === event.time;
    if (started) {
      this.finish('interrupted', event.time);
      if (!paused) this.begin(event.time);
    }
    if (!this.run) return;
    if (!paused) {
      this.buffer.push({ t: event.time, topic: this.deps.stateTopic, msg: toStateMessage(event) });
      if (started) this.keepEarlyCard(event.time);
      if (MARK_TEXT[event.code]) {
        this.run = { ...this.run, events: [...this.run.events, { t: event.time, label: EVENT_TEXT[event.code] }] };
      }
    }
    if (event.code === 'DONE') this.finish('done', event.time);
    else if (event.code === 'ESTOP_BUTTON') this.finish('estop', event.time);
  }

  private begin(time: number): void {
    this.run = {
      id: `run-${time}`, startedAt: time, endedAt: time, cardId: null, result: 'running', events: [], gaps: false,
    };
    this.buffer = [];
    this.seq = 0;
    this.lastSaved.clear();
    this.status.update((previous) => ({ ...previous, recording: true }));
  }

  /** 시작 전에 인식해 둔 카드는 이번 실행의 것이므로 함께 남깁니다. */
  private keepEarlyCard(time: number): void {
    const cardId = parseCardMessage(this.lastCard);
    this.lastCard = null;
    if (!this.run || !cardId) return;
    this.run = { ...this.run, cardId };
    this.buffer.push({ t: time, topic: this.deps.cardTopic, msg: { card_id: cardId } });
  }

  private finish(result: RunResult, time: number): void {
    if (!this.run) return;
    this.run = { ...this.run, result, endedAt: Math.max(this.run.endedAt, time) };
    // 다음 실행의 시작 전 카드와 섞이지 않게 지난 카드는 버립니다.
    this.lastCard = null;
    void this.flush();
    this.run = null;
    this.status.update((previous) => ({ ...previous, recording: false }));
  }

  private report(error: string | null): void {
    if (this.status.getSnapshot().error !== error) this.status.update((previous) => ({ ...previous, error }));
  }
}
