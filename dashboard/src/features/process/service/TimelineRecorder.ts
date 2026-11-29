import { Store } from '../../../shared/lib/Store';
import { recordTimeline, type TimelineRecord } from '../domain/timeline';
import type { ProcessStore } from './ProcessStore';

/**
 * 이번 실행의 타임라인을 쌓습니다.
 * 상태 전이 로그는 개수 제한이 있어, 긴 실행의 앞부분이 사라지지 않게 따로 보관합니다.
 */
export class TimelineRecorder {
  readonly record = new Store<TimelineRecord | null>(null);

  private unsubscribe: (() => void) | null = null;

  constructor(private readonly store: ProcessStore) {}

  start(): void {
    if (this.unsubscribe) return;
    this.unsubscribe = this.store.onEvent((event) => {
      const { process } = this.store.snapshot.getSnapshot();
      const next = recordTimeline(this.record.getSnapshot(), event, process);
      if (next !== this.record.getSnapshot()) this.record.set(next);
    });
  }

  stop(): void {
    this.unsubscribe?.();
    this.unsubscribe = null;
  }
}
