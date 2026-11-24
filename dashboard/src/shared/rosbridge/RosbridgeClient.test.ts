import { describe, expect, it } from 'vitest';
import type { ChannelHandlers, MessageChannel } from './MessageChannel';
import { RosbridgeClient } from './RosbridgeClient';
import type { Timers } from './Timers';

class FakeChannel implements MessageChannel {
  handlers!: ChannelHandlers;
  readonly sent: Array<Record<string, unknown>> = [];
  closed = false;

  open(handlers: ChannelHandlers): void {
    this.handlers = handlers;
  }
  send(text: string): void {
    this.sent.push(JSON.parse(text));
  }
  close(): void {
    this.closed = true;
  }
}

/** 예약한 일을 직접 실행해 볼 수 있는 가짜 시계 */
class FakeTimers implements Timers {
  readonly pending: Array<{ ms: number; task: () => void }> = [];
  after(ms: number, task: () => void): () => void {
    const entry = { ms, task };
    this.pending.push(entry);
    return () => this.pending.splice(this.pending.indexOf(entry), 1);
  }
  every(): () => void {
    return () => undefined;
  }
}

function setup() {
  const channels: FakeChannel[] = [];
  const timers = new FakeTimers();
  const client = new RosbridgeClient(() => {
    const channel = new FakeChannel();
    channels.push(channel);
    return channel;
  }, 2000, timers);
  return { client, channels, timers };
}

const SUBSCRIPTION = { topic: '/sim/ground_truth', type: 'geometry_msgs/PoseStamped', throttleMs: 50 };

describe('RosbridgeClient', () => {
  it('연결되면 구독 요청을 보낸다', () => {
    const { client, channels } = setup();
    client.subscribe(SUBSCRIPTION, () => undefined);
    client.start();
    expect(client.state.getSnapshot()).toBe('connecting');
    channels[0].handlers.onOpen();
    expect(client.state.getSnapshot()).toBe('open');
    expect(channels[0].sent).toEqual([
      { op: 'subscribe', topic: '/sim/ground_truth', type: 'geometry_msgs/PoseStamped', throttle_rate: 50 },
    ]);
  });

  it('throttleMs 가 0 이면 throttle_rate 를 보내지 않는다', () => {
    const { client, channels } = setup();
    client.subscribe({ ...SUBSCRIPTION, throttleMs: 0 }, () => undefined);
    client.start();
    channels[0].handlers.onOpen();
    expect(channels[0].sent[0]).not.toHaveProperty('throttle_rate');
  });

  it('같은 토픽의 publish 메시지만 핸들러에 전달한다', () => {
    const { client, channels } = setup();
    const received: unknown[] = [];
    client.subscribe(SUBSCRIPTION, (message) => received.push(message));
    client.start();
    channels[0].handlers.onOpen();
    channels[0].handlers.onMessage(JSON.stringify({ op: 'publish', topic: '/sim/ground_truth', msg: { a: 1 } }));
    channels[0].handlers.onMessage(JSON.stringify({ op: 'publish', topic: '/other', msg: { a: 2 } }));
    channels[0].handlers.onMessage(JSON.stringify({ op: 'service_response', topic: '/sim/ground_truth' }));
    expect(received).toEqual([{ a: 1 }]);
  });

  it('깨진 JSON 은 무시한다', () => {
    const { client, channels } = setup();
    const received: unknown[] = [];
    client.subscribe(SUBSCRIPTION, (message) => received.push(message));
    client.start();
    channels[0].handlers.onOpen();
    expect(() => channels[0].handlers.onMessage('{not json')).not.toThrow();
    expect(received).toEqual([]);
  });

  it('끊기면 정해진 시간 뒤 다시 연결하고 구독을 복원한다', () => {
    const { client, channels, timers } = setup();
    client.subscribe(SUBSCRIPTION, () => undefined);
    client.start();
    channels[0].handlers.onOpen();
    channels[0].handlers.onClose();
    expect(client.state.getSnapshot()).toBe('closed');
    expect(timers.pending).toHaveLength(1);
    expect(timers.pending[0].ms).toBe(2000);

    timers.pending[0].task();
    expect(channels).toHaveLength(2);
    channels[1].handlers.onOpen();
    expect(channels[1].sent[0]).toMatchObject({ op: 'subscribe', topic: '/sim/ground_truth' });
  });

  it('stop 하면 재연결하지 않고 연결을 닫는다', () => {
    const { client, channels, timers } = setup();
    client.start();
    channels[0].handlers.onOpen();
    client.stop();
    expect(channels[0].closed).toBe(true);
    expect(client.state.getSnapshot()).toBe('idle');
    channels[0].handlers.onClose();
    expect(timers.pending).toHaveLength(0);
  });

  it('구독을 취소하면 이후 메시지를 받지 않는다', () => {
    const { client, channels } = setup();
    const received: unknown[] = [];
    const cancel = client.subscribe(SUBSCRIPTION, (message) => received.push(message));
    client.start();
    channels[0].handlers.onOpen();
    cancel();
    channels[0].handlers.onMessage(JSON.stringify({ op: 'publish', topic: '/sim/ground_truth', msg: {} }));
    expect(received).toEqual([]);
    expect(channels[0].sent.at(-1)).toEqual({ op: 'unsubscribe', topic: '/sim/ground_truth' });
  });
});
