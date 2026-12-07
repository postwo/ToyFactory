import { systemClock, type Clock } from '../../../shared/lib/clock';
import { Store } from '../../../shared/lib/Store';
import { browserTimers, type Timers, type TopicSource } from '../../../shared/rosbridge';
import { receptionRow, type ReceptionRow, type ReceptionTopic } from '../domain/reception';

/** 가장 짧은 끊김 기준(0.5 s)보다 충분히 자주 받아야 정상이 끊김으로 보이지 않습니다. */
const THROTTLE_MS = 100;
const REFRESH_MS = 250;

/** 지켜보는 토픽의 마지막 수신 시각을 보관합니다. 내용은 읽지 않습니다. */
export class ReceptionMonitor {
  readonly rows: Store<readonly ReceptionRow[]>;

  private readonly receivedAt = new Map<string, number>();
  private cleanups: Array<() => void> = [];

  /** 연결이 끊긴 것과 토픽이 안 오는 것을 구분해 보여 주려고 함께 내보냅니다. */
  get connection(): TopicSource['state'] {
    return this.source.state;
  }

  constructor(
    private readonly source: TopicSource,
    private readonly topics: readonly ReceptionTopic[],
    private readonly clock: Clock = systemClock,
    private readonly timers: Timers = browserTimers,
  ) {
    this.rows = new Store<readonly ReceptionRow[]>(this.read());
  }

  start(): void {
    if (this.cleanups.length) return;
    this.cleanups = this.topics.map(({ name, type }) =>
      this.source.subscribe({ topic: name, type, throttleMs: THROTTLE_MS }, () => {
        this.receivedAt.set(name, this.clock.now());
      }));
    // 메시지마다 화면을 다시 그리면 너무 잦아, 정한 간격으로만 알립니다.
    this.cleanups.push(this.timers.every(REFRESH_MS, () => this.refresh()));
  }

  stop(): void {
    this.cleanups.forEach((cleanup) => cleanup());
    this.cleanups = [];
  }

  refresh(): void {
    this.rows.set(this.read());
  }

  private read(): ReceptionRow[] {
    const now = this.clock.now();
    return this.topics.map((topic) => receptionRow(topic, this.receivedAt.get(topic.name) ?? null, now));
  }
}
