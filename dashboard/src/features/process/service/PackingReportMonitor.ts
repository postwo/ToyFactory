import { systemClock, type Clock } from '../../../shared/lib/clock';
import type { TopicSource } from '../../../shared/rosbridge';
import { isRepeatedPacking, parsePackingReport } from '../domain/packingReport';
import type { ProcessStore } from './ProcessStore';

/** /packing/report 를 구독해 달라진 것만 공정 사건으로 남깁니다. */
export class PackingReportMonitor {
  static readonly MESSAGE_TYPE = 'std_msgs/String';

  private unsubscribe: (() => void) | null = null;

  constructor(
    private readonly source: TopicSource,
    private readonly topic: string,
    private readonly store: ProcessStore,
    private readonly clock: Clock = systemClock,
  ) {}

  start(): void {
    if (this.unsubscribe) return;
    // 받는 간격을 제한하면 정지 보고가 버려질 수 있어 모두 받습니다.
    const subscription = { topic: this.topic, type: PackingReportMonitor.MESSAGE_TYPE, throttleMs: 0 };
    this.unsubscribe = this.source.subscribe(subscription, (message) => {
      const event = parsePackingReport(message);
      if (!event || isRepeatedPacking(this.store.snapshot.getSnapshot().history, event)) return;
      this.store.apply({ time: this.clock.now(), ...event });
    });
  }

  stop(): void {
    this.unsubscribe?.();
    this.unsubscribe = null;
  }
}
