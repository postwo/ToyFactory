import { systemClock, type Clock } from '../../../shared/lib/clock';
import type { TopicSource } from '../../../shared/rosbridge';
import { isRepeatedPacking, parsePackingReport } from '../domain/packingReport';
import type { ProcessStore } from './ProcessStore';

/**
 * 접속한 직후 이 시간 안에 받은 보고는 지난 보고로 봅니다.
 * /packing/report 는 늦게 붙은 구독자에게 마지막 보고를 다시 주는 방식(transient_local)이고,
 * 서버 쪽 중계 노드가 지난 보고 여러 개를 접속하자마자 한꺼번에 넘기기도 합니다(2026-12-02 실측:
 * 새로고침 한 번에 PACKING·PACK_OK·PACK_RETRY 6건이 같은 초에 들어옴). 이것을 지금 일어난 사건으로 남기면 안 됩니다.
 */
export const REPLAY_WINDOW_MS = 2000;

/** /packing/report 를 구독해 달라진 것만 공정 사건으로 남깁니다. */
export class PackingReportMonitor {
  static readonly MESSAGE_TYPE = 'std_msgs/String';

  private unsubscribe: (() => void) | null = null;
  private stopWatching: (() => void) | null = null;
  /** 이 시각 전에 받은 보고는 접속하면서 다시 받은 지난 보고입니다. */
  private replayUntil = 0;

  constructor(
    private readonly source: TopicSource,
    private readonly topic: string,
    private readonly store: ProcessStore,
    private readonly clock: Clock = systemClock,
  ) {}

  start(): void {
    if (this.unsubscribe) return;
    // 다시 접속할 때마다 구독도 새로 맺어 지난 보고가 다시 오므로, 접속할 때마다 창을 엽니다.
    let previous = this.source.state.getSnapshot();
    if (previous === 'open') this.replayUntil = this.clock.now() + REPLAY_WINDOW_MS;
    this.stopWatching = this.source.state.subscribe(() => {
      const next = this.source.state.getSnapshot();
      if (next === 'open' && previous !== 'open') this.replayUntil = this.clock.now() + REPLAY_WINDOW_MS;
      previous = next;
    });
    // 받는 간격을 제한하면 정지 보고가 버려질 수 있어 모두 받습니다.
    const subscription = { topic: this.topic, type: PackingReportMonitor.MESSAGE_TYPE, throttleMs: 0 };
    this.unsubscribe = this.source.subscribe(subscription, (message) => {
      const now = this.clock.now();
      if (now < this.replayUntil) return;
      const event = parsePackingReport(message);
      if (!event || isRepeatedPacking(this.store.snapshot.getSnapshot().history, event)) return;
      this.store.apply({ time: now, ...event });
    });
  }

  stop(): void {
    this.unsubscribe?.();
    this.stopWatching?.();
    this.unsubscribe = null;
    this.stopWatching = null;
  }
}
