import { Store } from '../lib/Store';
import type { ChannelFactory, MessageChannel } from './MessageChannel';
import type { TopicSink, TopicSource } from './ports';
import { SubscriptionBook, requestChanged } from './SubscriptionBook';
import { browserTimers, type Timers } from './Timers';

export type ConnectionState = 'idle' | 'connecting' | 'open' | 'closed';

export interface TopicSubscription {
  readonly topic: string;
  readonly type: string;
  /** 같은 토픽을 이 간격(ms)보다 자주 보내지 않도록 서버에 요청합니다. 0 이면 제한 없음. */
  readonly throttleMs: number;
}

export type TopicHandler = (message: unknown) => void;

/**
 * rosbridge v2 프로토콜(JSON)의 구독과 발행만 구현한 클라이언트.
 * 끊기면 일정 간격으로 다시 붙고, 다시 붙으면 구독과 발행 등록을 자동으로 복원합니다.
 */
export class RosbridgeClient implements TopicSource, TopicSink {
  readonly state = new Store<ConnectionState>('idle');

  private readonly subscriptions = new SubscriptionBook();
  private readonly advertised = new Map<string, string>();
  private channel: MessageChannel | null = null;
  private cancelRetry: (() => void) | null = null;
  private running = false;

  constructor(
    private readonly createChannel: ChannelFactory,
    private readonly reconnectMs: number,
    private readonly timers: Timers = browserTimers,
    private readonly now: () => number = () => performance.now(),
  ) {}

  start(): void {
    if (this.running) return;
    this.running = true;
    this.connect();
  }

  stop(): void {
    this.running = false;
    this.cancelRetry?.();
    this.cancelRetry = null;
    this.channel?.close();
    this.channel = null;
    this.state.set('idle');
  }

  subscribe(subscription: TopicSubscription, handler: TopicHandler): () => void {
    const { topic } = subscription;
    const before = this.subscriptions.request(topic);
    const remove = this.subscriptions.add(subscription, handler);
    this.syncTopic(topic, before);
    return () => {
      const previous = this.subscriptions.request(topic);
      remove();
      this.syncTopic(topic, previous);
    };
  }

  /** 발행할 토픽을 알립니다. 연결 전에 불러도 되고, 다시 연결되면 자동으로 다시 알립니다. */
  advertise(topic: string, type: string): void {
    this.advertised.set(topic, type);
    if (this.state.getSnapshot() === 'open') this.sendAdvertise(topic, type);
  }

  /** 연결되어 있지 않으면 보내지 않고 false 를 돌려줍니다. 지난 명령을 쌓아 두었다가 보내지 않습니다. */
  publish(topic: string, message: unknown): boolean {
    if (this.state.getSnapshot() !== 'open' || !this.advertised.has(topic)) return false;
    this.channel?.send(JSON.stringify({ op: 'publish', topic, msg: message }));
    return true;
  }

  private sendAdvertise(topic: string, type: string): void {
    this.channel?.send(JSON.stringify({ op: 'advertise', topic, type }));
  }

  private connect(): void {
    this.state.set('connecting');
    const channel = this.createChannel();
    this.channel = channel;
    channel.open({
      onOpen: () => {
        this.advertised.forEach((type, topic) => this.sendAdvertise(topic, type));
        this.state.set('open');
        this.subscriptions.requests().forEach((request) => this.sendSubscribe(request));
      },
      onMessage: (text) => this.dispatch(text),
      onClose: () => this.handleClose(channel),
    });
  }

  private handleClose(closed: MessageChannel): void {
    if (this.channel !== closed) return;
    this.channel = null;
    this.state.set('closed');
    if (this.running) this.cancelRetry = this.timers.after(this.reconnectMs, () => this.connect());
  }

  /** 그 토픽의 합친 요청이 바뀌었으면 서버에 알립니다 (구독자가 모두 떠나면 구독 취소). */
  private syncTopic(topic: string, before: TopicSubscription | null): void {
    if (this.state.getSnapshot() !== 'open') return;
    const after = this.subscriptions.request(topic);
    if (!requestChanged(before, after)) return;
    if (after) this.sendSubscribe(after);
    else this.channel?.send(JSON.stringify({ op: 'unsubscribe', topic }));
  }

  private sendSubscribe(subscription: TopicSubscription): void {
    const request: Record<string, unknown> = { op: 'subscribe', topic: subscription.topic, type: subscription.type };
    if (subscription.throttleMs > 0) request.throttle_rate = subscription.throttleMs;
    this.channel?.send(JSON.stringify(request));
  }

  private dispatch(text: string): void {
    let packet: { op?: unknown; topic?: unknown; msg?: unknown };
    try {
      packet = JSON.parse(text);
    } catch {
      return;
    }
    if (packet.op !== 'publish' || typeof packet.topic !== 'string') return;
    this.subscriptions.deliver(packet.topic, packet.msg, this.now());
  }
}
