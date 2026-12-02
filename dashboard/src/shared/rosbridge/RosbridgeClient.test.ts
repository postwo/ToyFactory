import { describe, expect, it } from 'vitest';
import { RosbridgeClient } from './RosbridgeClient';
import { FakeChannel, FakeTimers } from './testDoubles';

function setup() {
  const channels: FakeChannel[] = [];
  const timers = new FakeTimers();
  const clock = { ms: 0 };
  const client = new RosbridgeClient(() => {
    const channel = new FakeChannel();
    channels.push(channel);
    return channel;
  }, 2000, timers, () => clock.ms);
  return { client, channels, timers, clock };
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

  it('발행 등록은 연결과 재연결 때마다 다시 알린다', () => {
    const { client, channels, timers } = setup();
    client.advertise('/cmd', 'geometry_msgs/Twist');
    client.start();
    channels[0].handlers.onOpen();
    channels[0].handlers.onClose();
    timers.pending[0].task();
    channels[1].handlers.onOpen();
    const advertise = { op: 'advertise', topic: '/cmd', type: 'geometry_msgs/Twist' };
    expect(channels[0].sent).toEqual([advertise]);
    expect(channels[1].sent).toEqual([advertise]);
  });

  it('연결 전이거나 알리지 않은 토픽은 발행하지 않는다', () => {
    const { client, channels } = setup();
    client.advertise('/cmd', 'geometry_msgs/Twist');
    client.start();
    expect(client.publish('/cmd', { a: 1 })).toBe(false);
    channels[0].handlers.onOpen();
    expect(client.publish('/other', { a: 1 })).toBe(false);
    expect(client.publish('/cmd', { a: 1 })).toBe(true);
    expect(channels[0].sent.at(-1)).toEqual({ op: 'publish', topic: '/cmd', msg: { a: 1 } });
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

  describe('같은 토픽을 여러 곳에서 구독할 때', () => {
    const CAMERA = '/limo/real/camera/image_raw/compressed';
    const camera = (throttleMs: number) => ({ topic: CAMERA, type: 'sensor_msgs/CompressedImage', throttleMs });
    const frame = (channel: FakeChannel) => channel.publish(CAMERA, { data: 'x' });

    it('서버에는 토픽마다 구독을 하나만 보내고, 제한이 없는 구독자가 있으면 제한을 걸지 않는다 (화면 영상이 1초에 한 장이 되던 문제)', () => {
      const { client, channels } = setup();
      client.subscribe(camera(0), () => undefined);
      client.subscribe(camera(1000), () => undefined);   // 녹화용
      client.start();
      channels[0].handlers.onOpen();
      expect(channels[0].sent).toEqual([{ op: 'subscribe', topic: CAMERA, type: 'sensor_msgs/CompressedImage' }]);
    });

    it('구독자마다 자기 속도 제한만큼만 받는다', () => {
      const { client, channels, clock } = setup();
      const live: unknown[] = [];
      const recorded: unknown[] = [];
      client.subscribe(camera(0), (m) => live.push(m));
      client.subscribe(camera(1000), (m) => recorded.push(m));
      client.start();
      channels[0].handlers.onOpen();
      for (let i = 0; i < 90; i += 1) {       // 30 Hz 로 3초
        clock.ms = i * 33;
        frame(channels[0]);
      }
      expect(live).toHaveLength(90);
      expect(recorded).toHaveLength(3);        // 0초, 1초, 2초
    });

    it('연결된 뒤에 더 빠른 구독자가 오면 제한을 풀어 다시 구독하고, 그 구독자가 떠나면 다시 제한한다', () => {
      const { client, channels } = setup();
      client.subscribe(camera(1000), () => undefined);
      client.start();
      channels[0].handlers.onOpen();
      const leave = client.subscribe(camera(0), () => undefined);
      expect(channels[0].sent.at(-1)).toEqual({ op: 'subscribe', topic: CAMERA, type: 'sensor_msgs/CompressedImage' });
      leave();
      expect(channels[0].sent.at(-1)).toEqual({ op: 'subscribe', topic: CAMERA, type: 'sensor_msgs/CompressedImage', throttle_rate: 1000 });
    });

    it('한 구독자가 떠나도 다른 구독자가 있으면 서버 구독을 끊지 않고, 마지막이 떠나면 끊는다', () => {
      const { client, channels } = setup();
      const received: unknown[] = [];
      const leaveFirst = client.subscribe(camera(0), () => undefined);
      client.subscribe(camera(0), (m) => received.push(m));
      client.start();
      channels[0].handlers.onOpen();
      const before = channels[0].sent.length;
      leaveFirst();
      expect(channels[0].sent).toHaveLength(before);       // 취소 요청을 보내지 않는다
      frame(channels[0]);
      expect(received).toHaveLength(1);
    });

    it('다시 연결되면 토픽마다 하나만 복원한다', () => {
      const { client, channels, timers } = setup();
      client.subscribe(camera(0), () => undefined);
      client.subscribe(camera(1000), () => undefined);
      client.start();
      channels[0].handlers.onOpen();
      channels[0].handlers.onClose();
      timers.pending[0].task();
      channels[1].handlers.onOpen();
      expect(channels[1].sent).toEqual([{ op: 'subscribe', topic: CAMERA, type: 'sensor_msgs/CompressedImage' }]);
    });
  });

  it('같은 토픽을 받는 곳이 남아 있으면 하나를 끊어도 unsubscribe 를 보내지 않는다', () => {
    const { client, channels } = setup();
    client.start();
    channels[0].handlers.onOpen();
    const received: string[] = [];
    const cancelVideo = client.subscribe(SUBSCRIPTION, () => received.push('video'));
    const cancelRate = client.subscribe({ ...SUBSCRIPTION, throttleMs: 0 }, () => received.push('rate'));
    cancelVideo();
    expect(channels[0].sent.some((packet) => packet.op === 'unsubscribe')).toBe(false);
    channels[0].handlers.onMessage(JSON.stringify({ op: 'publish', topic: '/sim/ground_truth', msg: {} }));
    expect(received).toEqual(['rate']);
    cancelRate();
    expect(channels[0].sent.at(-1)).toEqual({ op: 'unsubscribe', topic: '/sim/ground_truth' });
  });
});
