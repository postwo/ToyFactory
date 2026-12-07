import { systemClock, type Clock } from '../../../shared/lib/clock';
import type { SessionSaved } from '../../../shared/lib/SessionSaved';
import { Store } from '../../../shared/lib/Store';
import type { TopicSource } from '../../../shared/rosbridge';
import type { EventCode, ProcessEvent } from '../domain/events';
import { isDuplicateEvent } from '../domain/packingReport';
import { parseStateEvent } from '../domain/parseStateEvent';
import { acknowledgeDone, acknowledgeReset, INITIAL_STATE, reduceProcess, type ProcessState } from '../domain/processState';

export interface ProcessSnapshot {
  readonly process: ProcessState;
  /** 받은 사건, 최신 순 */
  readonly history: readonly ProcessEvent[];
}

export type EventListener = (event: ProcessEvent) => void;

const isSnapshot = (value: unknown) => {
  const v = value as Partial<ProcessSnapshot> | null;
  return typeof v?.process?.mode === 'string' && Array.isArray(v.history);
};

/** /state_event 를 구독해 지금 공정 상태를 보관합니다. */
export class ProcessStore {
  static readonly HISTORY_LIMIT = 100;
  static readonly MESSAGE_TYPE = 'std_msgs/String';

  readonly snapshot: Store<ProcessSnapshot>;

  private readonly listeners = new Set<EventListener>();
  private unsubscribe: (() => void) | null = null;

  constructor(
    private readonly source: TopicSource,
    private readonly topic: string,
    private readonly clock: Clock = systemClock,
    /** 있으면 새로고침 전의 단계 진행·키트박스·사건 목록을 이어 보여 줍니다. */
    saved?: SessionSaved<ProcessSnapshot>,
  ) {
    const before = saved?.load(isSnapshot);
    this.snapshot = new Store<ProcessSnapshot>(
      before ? { process: { ...INITIAL_STATE, ...before.process }, history: before.history } : { process: INITIAL_STATE, history: [] });
    if (saved) this.snapshot.subscribe(() => saved.save(this.snapshot.getSnapshot()));
  }

  start(): void {
    if (this.unsubscribe) return;
    const subscription = { topic: this.topic, type: ProcessStore.MESSAGE_TYPE, throttleMs: 0 };
    this.unsubscribe = this.source.subscribe(subscription, (message) => {
      const event = parseStateEvent(message, this.clock.now());
      // 같은 일을 두 길(/packing/report 와 /state_event)이나 중계 노드로 두 번 받으면 한 번만 남깁니다.
      if (event && !isDuplicateEvent(this.snapshot.getSnapshot().history, event)) this.apply(event);
    });
  }

  stop(): void {
    this.unsubscribe?.();
    this.unsubscribe = null;
  }

  apply(event: ProcessEvent): void {
    this.snapshot.update(({ process, history }) => ({
      process: reduceProcess(process, event),
      history: [event, ...history].slice(0, ProcessStore.HISTORY_LIMIT),
    }));
    this.listeners.forEach((listener) => listener(event));
  }

  /** 로봇이 보낸 것이 아니라 대시보드가 확인한 사건을 남깁니다. */
  record(code: EventCode): void {
    this.apply({ time: this.clock.now(), code });
  }

  reset(): void {
    this.snapshot.update((previous) => ({ ...previous, process: acknowledgeReset(previous.process) }));
  }

  collected(): void {
    this.snapshot.update((previous) => ({ ...previous, process: acknowledgeDone(previous.process) }));
  }

  onEvent(listener: EventListener): () => void {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  }
}
