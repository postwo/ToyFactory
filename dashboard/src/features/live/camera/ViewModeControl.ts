import { Store } from '../../../shared/lib/Store';
import type { TopicSink, TopicSource } from '../../../shared/rosbridge/ports';

/** 인식 화면(live_workbox.py)의 모드. 그 창에서 누르는 1·2·3 키와 같습니다. */
export const VIEW_MODES = [
  { key: '1', label: '작업박스' },
  { key: '2', label: '키트박스' },
  { key: '3', label: '팀원 키트박스' },
] as const;

export type ViewModeKey = (typeof VIEW_MODES)[number]['key'];

const MODE_TOPIC = '/kitting/workbox_view/mode';
const STATE_TOPIC = '/kitting/workbox_view/mode_state';
const TYPE = 'std_msgs/String';

const isKey = (value: unknown): value is ViewModeKey => VIEW_MODES.some((mode) => mode.key === value);

/**
 * 화면 모드를 바꿔 달라고 보내고, 인식 프로그램이 알려 주는 지금 모드를 보관합니다.
 * 눌렀다고 바로 바꿔 표시하지 않습니다. 알려 온 값만 믿습니다.
 */
export class ViewModeControl {
  readonly current = new Store<ViewModeKey | null>(null);
  private readonly stop: () => void;

  constructor(private readonly client: TopicSink & TopicSource) {
    client.advertise(MODE_TOPIC, TYPE);
    this.stop = client.subscribe({ topic: STATE_TOPIC, type: TYPE, throttleMs: 0 }, (message) => {
      const data = (message as { data?: unknown } | null)?.data;
      if (isKey(data) && data !== this.current.getSnapshot()) this.current.set(data);
    });
  }

  select(key: ViewModeKey): void {
    this.client.publish(MODE_TOPIC, { data: key });
  }

  dispose(): void {
    this.stop();
  }
}
