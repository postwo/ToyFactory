import { systemClock, type Clock } from '../../../shared/lib/clock';
import { Store } from '../../../shared/lib/Store';
import { browserTimers, type Timers } from '../../../shared/rosbridge';
import { openingPosition, runDuration, type RecordedMessage, type RunMeta } from '../domain/recording';
import { ReplayClock, ReplaySource, ReplayTimers, type ReplayPublisher } from './replayPorts';
import type { Recorder } from './Recorder';
import type { RunStore } from './RunStore';

/** 재현 화면 한 벌. 실시간과 같은 화면 코드가 이 객체들을 봅니다. */
export interface ReplaySession<T> {
  readonly view: T;
  dispose(): void;
}

export type SessionFactory<T> = (source: ReplaySource, clock: ReplayClock, timers: ReplayTimers) => ReplaySession<T>;

export interface ReplayState<T> {
  /** 실시간이면 null */
  readonly view: T | null;
  readonly runs: readonly RunMeta[];
  /** 고른 실행. 아직 고르지 않았으면 null */
  readonly run: RunMeta | null;
  /** 실행 시작부터의 ms */
  readonly position: number;
  readonly playing: boolean;
  readonly loading: boolean;
  readonly error: string | null;
}

export const PLAY_TICK_MS = 100;
/** Unity 는 이 신호가 몇 초 끊기면 대시보드가 닫힌 것으로 보고 실시간으로 돌아갑니다. */
export const HEARTBEAT_MS = 1000;

interface Playing<T> {
  readonly session: ReplaySession<T>;
  readonly source: ReplaySource;
  readonly clock: ReplayClock;
  readonly timers: ReplayTimers;
  /** 다음에 흘려보낼 메시지의 번호 */
  next: number;
}

export interface ReplayDependencies<T> {
  readonly store: RunStore;
  readonly recorder: Recorder;
  readonly publisher: ReplayPublisher;
  readonly createSession: SessionFactory<T>;
  /** 재생 속도를 재는 실제 시계 */
  readonly clock?: Clock;
  readonly timers?: Timers;
}

const live = <T>(): ReplayState<T> => ({
  view: null, runs: [], run: null, position: 0, playing: false, loading: false, error: null,
});

/**
 * 재현 모드(명세 5-2, 5-3). 시점을 뒤로 옮기면 화면 한 벌을 새로 만들어 처음부터 다시 흘려보내고,
 * 앞으로 옮기거나 재생할 때는 이어서 흘려보냅니다.
 */
export class ReplayController<T> {
  readonly state = new Store<ReplayState<T>>(live<T>());

  private current: Playing<T> | null = null;
  private messages: readonly RecordedMessage[] = [];
  private stopTick: (() => void) | null = null;
  private stopHeartbeat: (() => void) | null = null;
  private lastTickAt = 0;
  /** 늦게 끝난 이전 불러오기가 화면을 덮지 않게 요청마다 늘립니다. */
  private request = 0;
  private readonly clock: Clock;
  private readonly timers: Timers;

  constructor(private readonly deps: ReplayDependencies<T>) {
    this.clock = deps.clock ?? systemClock;
    this.timers = deps.timers ?? browserTimers;
  }

  /** 재현 모드로 들어가 기록 목록을 보여 줍니다. */
  async enter(): Promise<void> {
    if (this.state.getSnapshot().view !== null) return;
    // 불러오기 전에 녹화를 멈추고, 지금까지의 것은 저장해 목록에 나오게 합니다.
    const saved = this.deps.recorder.flush();
    this.deps.recorder.setPaused(true);
    this.messages = [];
    this.rebuild(0);
    const request = this.begin();
    try {
      await saved;
      const runs = await this.deps.store.listRuns();
      if (request === this.request) this.patch({ runs, loading: false });
    } catch (error) {
      this.fail(request, error);
    }
  }

  async open(run: RunMeta): Promise<void> {
    if (this.state.getSnapshot().view === null) return;
    this.pause();
    const request = this.begin();
    try {
      const messages = await this.deps.store.loadMessages(run.id);
      if (request !== this.request) return;
      this.messages = [...messages].sort((a, b) => a.t - b.t);
      this.patch({ run, loading: false });
      this.deps.publisher.load(this.messages);
      this.rebuild(openingPosition(run));
      this.stopHeartbeat ??= this.timers.every(HEARTBEAT_MS, () => this.heartbeat());
    } catch (error) {
      this.fail(request, error);
    }
  }

  seek(position: number): void {
    const { run, position: from } = this.state.getSnapshot();
    if (!run) return;
    const target = Math.min(Math.max(position, 0), runDuration(run));
    if (target < from) this.rebuild(target);
    else this.moveTo(target, true);
    // 알람 간격을 다시 재지 않으면 옮긴 직후 한 번 크게 건너뜁니다.
    this.lastTickAt = this.clock.now();
  }

  play(): void {
    const { run, position, playing } = this.state.getSnapshot();
    if (!run || playing) return;
    if (position >= runDuration(run)) this.rebuild(0);
    this.lastTickAt = this.clock.now();
    this.patch({ playing: true });
    this.stopTick = this.timers.every(PLAY_TICK_MS, () => this.tick());
  }

  pause(): void {
    this.stopTick?.();
    this.stopTick = null;
    if (!this.state.getSnapshot().playing) return;
    this.patch({ playing: false });
    this.announce(false);
  }

  /** 실시간으로 돌아갑니다. */
  exit(): void {
    if (this.state.getSnapshot().view === null) return;
    this.pause();
    this.request += 1;
    this.stopHeartbeat?.();
    this.stopHeartbeat = null;
    this.deps.publisher.load([]);
    this.current?.session.dispose();
    this.current = null;
    this.messages = [];
    this.deps.publisher.control({ run_id: '', t: 0, playing: false, seeking: false });
    this.state.set(live<T>());
    this.deps.recorder.setPaused(false);
  }

  private tick(): void {
    const { run, position } = this.state.getSnapshot();
    if (!run) return;
    const now = this.clock.now();
    const target = Math.min(position + (now - this.lastTickAt), runDuration(run));
    this.lastTickAt = now;
    this.moveTo(target, false);
    if (target >= runDuration(run)) this.pause();
  }

  /** 화면을 새로 만들고 처음부터 position 까지 다시 흘려보냅니다. */
  private rebuild(position: number): void {
    this.current?.session.dispose();
    this.deps.publisher.rewind();
    const source = new ReplaySource();
    const clock = new ReplayClock(this.state.getSnapshot().run?.startedAt ?? 0);
    const timers = new ReplayTimers();
    const session = this.deps.createSession(source, clock, timers);
    this.current = { session, source, clock, timers, next: 0 };
    this.moveTo(position, true);
    this.patch({ view: session.view });
  }

  private moveTo(position: number, seeking: boolean): void {
    const current = this.current;
    const run = this.state.getSnapshot().run;
    if (!current) return;
    const target = (run?.startedAt ?? 0) + position;
    // 시점을 옮길 때는 지나온 값을 모두 보내지 않고 Unity 입력의 마지막 값만 보냅니다.
    const latest = new Map<string, unknown>();
    while (current.next < this.messages.length && this.messages[current.next]!.t <= target) {
      const { t, topic, msg } = this.messages[current.next]!;
      current.clock.time = t;
      current.source.emit(topic, msg);
      if (seeking) latest.set(topic, msg);
      else this.deps.publisher.forward(topic, msg);
      current.next += 1;
    }
    current.clock.time = target;
    current.timers.tick();
    this.patch({ position });
    if (!run) return;
    this.announce(this.state.getSnapshot().playing, seeking);
    latest.forEach((msg, topic) => this.deps.publisher.forward(topic, msg));
  }

  private heartbeat(): void {
    this.announce(this.state.getSnapshot().playing);
    this.deps.publisher.resend();
  }

  private announce(playing: boolean, seeking = false): void {
    const { run, position } = this.state.getSnapshot();
    if (run) this.deps.publisher.control({ run_id: run.id, t: position / 1000, playing, seeking });
  }

  private begin(): number {
    this.request += 1;
    this.patch({ loading: true, error: null });
    return this.request;
  }

  private fail(request: number, error: unknown): void {
    if (request !== this.request) return;
    this.patch({ loading: false, error: error instanceof Error ? error.message : String(error) });
  }

  private patch(change: Partial<ReplayState<T>>): void {
    this.state.update((previous) => ({ ...previous, ...change }));
  }
}
