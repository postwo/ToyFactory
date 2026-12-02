import type { TopicHandler, TopicSubscription } from './RosbridgeClient';

interface Entry {
  readonly subscription: TopicSubscription;
  readonly handler: TopicHandler;
  lastDeliveredMs: number | null;
}

/**
 * 토픽별 구독자 목록. rosbridge 는 한 연결에서 같은 토픽을 한 번만 구독할 수 있어서(나중 구독이 앞의 것을 덮어씁니다),
 * 구독자가 여럿이어도 서버에는 토픽마다 하나의 합친 요청만 보내고, 구독자별 속도 제한은 여기서 나눠 적용합니다.
 * (같은 영상 토픽을 화면은 제한 없이, 녹화는 1초에 한 장으로 구독하면 화면까지 1초에 한 장이 되던 문제를 막습니다.)
 */
export class SubscriptionBook {
  private readonly entries = new Set<Entry>();

  add(subscription: TopicSubscription, handler: TopicHandler): () => void {
    const entry: Entry = { subscription, handler, lastDeliveredMs: null };
    this.entries.add(entry);
    return () => {
      this.entries.delete(entry);
    };
  }

  /**
   * 그 토픽에 서버로 보낼 합친 요청. 구독자가 없으면 null.
   * 속도 제한은 가장 빠른 구독자에 맞춥니다 (하나라도 제한이 없으면 제한 없음).
   */
  request(topic: string): TopicSubscription | null {
    const mine = [...this.entries].filter((entry) => entry.subscription.topic === topic);
    if (mine.length === 0) return null;
    const throttleMs = mine.some((entry) => entry.subscription.throttleMs <= 0)
      ? 0
      : Math.min(...mine.map((entry) => entry.subscription.throttleMs));
    return { topic, type: mine[0].subscription.type, throttleMs };
  }

  /** 서버에 보내야 하는 요청 전부 (토픽마다 하나) */
  requests(): TopicSubscription[] {
    const topics = new Set([...this.entries].map((entry) => entry.subscription.topic));
    return [...topics].map((topic) => this.request(topic) as TopicSubscription);
  }

  /**
   * 받은 메시지를 그 토픽의 구독자에게 나눠 줍니다.
   * 서버는 합친 요청(가장 빠른 구독자) 속도로 보내므로, 그보다 느리게 받겠다는 구독자에게만 자기 속도 제한을 적용합니다.
   * 서버 속도와 같은 구독자는 거르지 않습니다 (서버가 이미 맞춰 보냅니다).
   */
  deliver(topic: string, message: unknown, nowMs: number): void {
    const serverThrottleMs = this.request(topic)?.throttleMs ?? 0;
    this.entries.forEach((entry) => {
      if (entry.subscription.topic !== topic) return;
      const { throttleMs } = entry.subscription;
      const slowerThanServer = throttleMs > serverThrottleMs;
      if (slowerThanServer && entry.lastDeliveredMs !== null && nowMs - entry.lastDeliveredMs < throttleMs) return;
      entry.lastDeliveredMs = nowMs;
      entry.handler(message);
    });
  }
}

/** 서버에 다시 보내야 할 만큼 다른 요청인가 */
export function requestChanged(before: TopicSubscription | null, after: TopicSubscription | null): boolean {
  return before?.throttleMs !== after?.throttleMs || before?.type !== after?.type;
}
