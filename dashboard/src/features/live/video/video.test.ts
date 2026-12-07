import { describe, expect, it } from 'vitest';
import { RosbridgeClient, type Timers } from '../../../shared/rosbridge';
import { FakeChannel } from '../../../shared/rosbridge/testDoubles';
import { CompressedImageParser } from './CompressedImageParser';
import { VideoFeed } from './VideoFeed';

const TOPIC = '/sim/overview_camera/image_raw/compressed';
const NO_TIMERS: Timers = { after: () => () => undefined, every: () => () => undefined };

describe('CompressedImageParser', () => {
  const parser = new CompressedImageParser();

  it('jpeg 는 image/jpeg data URL 로 만든다', () => {
    expect(parser.parse({ format: 'jpeg', data: 'QUJD' })?.src).toBe('data:image/jpeg;base64,QUJD');
  });

  it('format 에 png 가 있으면 image/png 로 만든다', () => {
    expect(parser.parse({ format: 'rgb8; PNG compressed', data: 'QUJD' })?.src).toBe('data:image/png;base64,QUJD');
  });

  it('format 이 없어도 jpeg 로 본다', () => {
    expect(parser.parse({ data: 'QUJD' })?.src).toBe('data:image/jpeg;base64,QUJD');
  });

  it.each([
    ['null', null],
    ['문자열', 'frame'],
    ['data 없음', { format: 'jpeg' }],
    ['data 가 빈 문자열', { format: 'jpeg', data: '' }],
    ['data 가 숫자 배열', { format: 'jpeg', data: [1, 2, 3] }],
  ])('형식이 틀리면 null: %s', (_name, message) => {
    expect(parser.parse(message)).toBeNull();
  });
});

function setup(enabled = true) {
  const channel = new FakeChannel();
  const client = new RosbridgeClient(() => channel, 2000, NO_TIMERS);
  const clock = { now: 0 };
  const feed = new VideoFeed(
    { enabled, topic: TOPIC, type: 'sensor_msgs/CompressedImage', throttleMs: 100, staleMs: 1000 },
    client, new CompressedImageParser(), () => clock.now, NO_TIMERS,
  );
  return { feed, client, channel, clock };
}

describe('VideoFeed', () => {
  it('연결되면 영상 토픽을 throttle 과 함께 구독한다', () => {
    const { feed, client, channel } = setup();
    feed.start();
    client.start();
    channel.handlers.onOpen();
    expect(channel.sent).toEqual([
      { op: 'subscribe', topic: TOPIC, type: 'sensor_msgs/CompressedImage', throttle_rate: 100 },
    ]);
  });

  it('프레임을 받으면 마지막 프레임을 보관하고 live 가 된다', () => {
    const { feed, client, channel } = setup();
    feed.start();
    client.start();
    channel.handlers.onOpen();
    expect(feed.state.getSnapshot()).toBe('waiting');
    expect(feed.frame.getSnapshot()).toBeNull();
    channel.publish(TOPIC, { format: 'jpeg', data: 'QUJD' });
    expect(feed.frame.getSnapshot()?.src).toBe('data:image/jpeg;base64,QUJD');
    expect(feed.state.getSnapshot()).toBe('live');
  });

  it('해석할 수 없는 프레임은 무시하고 이전 프레임을 유지한다', () => {
    const { feed, client, channel } = setup();
    feed.start();
    client.start();
    channel.handlers.onOpen();
    channel.publish(TOPIC, { format: 'jpeg', data: 'QUJD' });
    channel.publish(TOPIC, { format: 'jpeg' });
    expect(feed.frame.getSnapshot()?.src).toBe('data:image/jpeg;base64,QUJD');
  });

  it('staleMs 가 지나면 stale 이 되고 마지막 프레임은 남는다', () => {
    const ticks: Array<() => void> = [];
    const timers: Timers = { after: () => () => undefined, every: (_ms, task) => { ticks.push(task); return () => undefined; } };
    const channel = new FakeChannel();
    const client = new RosbridgeClient(() => channel, 2000, timers);
    const clock = { now: 0 };
    const feed = new VideoFeed(
      { enabled: true, topic: TOPIC, type: 'sensor_msgs/CompressedImage', throttleMs: 100, staleMs: 1000 },
      client, new CompressedImageParser(), () => clock.now, timers,
    );
    feed.start();
    client.start();
    channel.handlers.onOpen();
    channel.publish(TOPIC, { format: 'jpeg', data: 'QUJD' });
    expect(feed.state.getSnapshot()).toBe('live');

    clock.now = 1500;
    ticks.forEach((tick) => tick());
    expect(feed.state.getSnapshot()).toBe('stale');
    expect(feed.frame.getSnapshot()).not.toBeNull();
  });

  it('꺼져 있으면 disabled 이고 구독하지 않는다', () => {
    const { feed, client, channel } = setup(false);
    feed.start();
    client.start();
    channel.handlers.onOpen();
    expect(feed.state.getSnapshot()).toBe('disabled');
    expect(channel.sent).toEqual([]);
  });

  it('stop 하면 프레임을 비운다', () => {
    const { feed, client, channel } = setup();
    feed.start();
    client.start();
    channel.handlers.onOpen();
    channel.publish(TOPIC, { format: 'jpeg', data: 'QUJD' });
    feed.stop();
    expect(feed.frame.getSnapshot()).toBeNull();
  });
});
