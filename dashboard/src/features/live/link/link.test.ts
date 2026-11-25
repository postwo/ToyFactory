import { describe, expect, it } from 'vitest';
import { RosbridgeClient, type Timers } from '../../../shared/rosbridge';
import { FakeChannel } from '../../../shared/rosbridge/testDoubles';
import { PoseStampedParser } from './PoseStampedParser';
import { PoseTracker } from './PoseTracker';
import { UnityLink } from './UnityLink';
import { UnityTopDownMapper } from './UnityTopDownMapper';

const quaternionOfYaw = (yaw: number) => ({ x: 0, y: 0, z: Math.sin(yaw / 2), w: Math.cos(yaw / 2) });
const poseMessage = (x: number, y: number, yaw: number) => ({
  header: {}, pose: { position: { x, y, z: 0 }, orientation: quaternionOfYaw(yaw) },
});

describe('PoseStampedParser', () => {
  const parser = new PoseStampedParser();

  it('위치와 yaw 를 읽는다', () => {
    const pose = parser.parse(poseMessage(1.5, -0.5, Math.PI / 2));
    expect(pose?.x).toBeCloseTo(1.5);
    expect(pose?.y).toBeCloseTo(-0.5);
    expect(pose?.yaw).toBeCloseTo(Math.PI / 2);
  });

  it.each([
    ['null', null],
    ['문자열', 'pose'],
    ['pose 없음', { header: {} }],
    ['방향 없음', { pose: { position: { x: 0, y: 0 } } }],
    ['숫자 아님', { pose: { position: { x: '1', y: 0 }, orientation: { x: 0, y: 0, z: 0, w: 1 } } }],
    ['NaN', { pose: { position: { x: NaN, y: 0 }, orientation: { x: 0, y: 0, z: 0, w: 1 } } }],
  ])('형식이 틀리면 null: %s', (_name, message) => {
    expect(parser.parse(message)).toBeNull();
  });
});

describe('UnityTopDownMapper', () => {
  const mapper = new UnityTopDownMapper();

  it('씬의 LIMO 초기 위치를 같은 자리, 왼쪽 방향으로 옮긴다', () => {
    // Unity (x 1.3, z -0.643, yaw -90) 를 FLU 로 보낸 값
    const placement = mapper.toPlan({ x: -0.643, y: -1.3, yaw: Math.PI / 2 });
    expect(placement.at[0]).toBeCloseTo(1.3);
    expect(placement.at[1]).toBeCloseTo(0.643);
    expect(Math.cos(placement.heading)).toBeCloseTo(-1);
    expect(Math.sin(placement.heading)).toBeCloseTo(0);
  });

  it('Unity 앞쪽(+z)을 보면 화면 위를 향한다', () => {
    expect(mapper.toPlan({ x: 0, y: 0, yaw: 0 }).heading).toBeCloseTo(-Math.PI / 2);
  });
});

describe('PoseTracker', () => {
  const options = { staleMs: 1000, maxExtrapolateMs: 150 };
  const at = (x: number, heading = 0) => ({ at: [x, 0] as const, heading });

  it('받은 적이 없으면 null', () => {
    expect(new PoseTracker(options).current(0)).toBeNull();
  });

  it('값이 하나뿐이면 그 값을 그대로 쓴다', () => {
    const tracker = new PoseTracker(options);
    tracker.push(at(1), 0);
    expect(tracker.current(50)?.at[0]).toBe(1);
  });

  it('마지막 속도로 이어서 그린다', () => {
    const tracker = new PoseTracker(options);
    tracker.push(at(0), 0);
    tracker.push(at(0.1), 100);
    expect(tracker.current(150)?.at[0]).toBeCloseTo(0.15);
  });

  it('이어 그리는 시간은 maxExtrapolateMs 까지만', () => {
    const tracker = new PoseTracker(options);
    tracker.push(at(0), 0);
    tracker.push(at(0.1), 100);
    expect(tracker.current(100 + 900)?.at[0]).toBeCloseTo(0.1 + 0.1 * 1.5);
  });

  it('방향은 짧은 쪽으로 돌린다 (π 경계)', () => {
    const tracker = new PoseTracker(options);
    tracker.push(at(0, Math.PI - 0.1), 0);
    tracker.push(at(0, -Math.PI + 0.1), 100);
    const heading = tracker.current(150)?.heading ?? 0;
    expect(Math.abs(Math.abs(heading) - Math.PI)).toBeLessThan(0.3);
    expect(Math.abs(heading)).toBeGreaterThan(Math.PI - 0.3);
  });

  it('staleMs 가 지나면 null', () => {
    const tracker = new PoseTracker(options);
    tracker.push(at(1), 0);
    expect(tracker.current(1001)).toBeNull();
  });
});

const NO_TIMERS: Timers = { after: () => () => undefined, every: () => () => undefined };

function setupLink(enabled: boolean) {
  const channel = new FakeChannel();
  const settings = {
    enabled, groundTruthTopic: '/sim/ground_truth', groundTruthType: 'geometry_msgs/PoseStamped', throttleMs: 50, staleMs: 1000,
  };
  const clock = { now: 0 };
  const client = new RosbridgeClient(() => channel, 2000, NO_TIMERS);
  const link = new UnityLink(
    settings,
    client,
    new PoseStampedParser(),
    new UnityTopDownMapper(),
    new PoseTracker({ staleMs: 1000, maxExtrapolateMs: 150 }),
    () => clock.now,
    NO_TIMERS,
  );
  return { link, client, channel, clock };
}

const publish = (channel: FakeChannel, x: number) => channel.publish('/sim/ground_truth', poseMessage(x, 0, 0));

describe('UnityLink', () => {
  it('꺼져 있으면 disabled 이고 구독하지 않는다', () => {
    const { link, client, channel } = setupLink(false);
    link.start();
    client.start();
    expect(link.state.getSnapshot()).toBe('disabled');
    channel.handlers.onOpen();
    expect(channel.sent).toEqual([]);
    expect(link.current(0)).toBeNull();
  });

  it('접속 → 값 대기 → 수신 중 → 끊김 순으로 상태가 바뀐다', () => {
    const { link, client, channel, clock } = setupLink(true);
    link.start();
    client.start();
    expect(link.state.getSnapshot()).toBe('connecting');
    channel.handlers.onOpen();
    expect(link.state.getSnapshot()).toBe('waiting');
    publish(channel, 1);
    expect(link.state.getSnapshot()).toBe('live');
    // ROS x(Unity 앞쪽) 1 m 는 평면도에서 위로 1 m
    expect(link.current(0)?.at[1]).toBeCloseTo(-1);
    clock.now = 2000;
    channel.handlers.onMessage('{}');
    expect(link.current(clock.now)).toBeNull();
  });

  it('연결이 끊기면 offline', () => {
    const { link, client, channel } = setupLink(true);
    link.start();
    client.start();
    channel.handlers.onOpen();
    channel.handlers.onClose();
    expect(link.state.getSnapshot()).toBe('offline');
  });

  it('해석할 수 없는 메시지는 무시한다', () => {
    const { link, client, channel } = setupLink(true);
    link.start();
    client.start();
    channel.handlers.onOpen();
    channel.publish('/sim/ground_truth', { bad: true });
    expect(link.state.getSnapshot()).toBe('waiting');
  });
});
