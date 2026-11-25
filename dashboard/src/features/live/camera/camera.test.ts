import { describe, expect, it } from 'vitest';
import type { UnityCameraConfig } from '../../../config/env';
import { RosbridgeClient } from '../../../shared/rosbridge';
import { FakeChannel, FakeTimers } from '../../../shared/rosbridge/testDoubles';
import { CameraControl } from './CameraControl';
import { HOME_VIEW, pan, rotate, toTwist, zoom } from './OrbitView';

const CONFIG: UnityCameraConfig = {
  enabled: true,
  topic: '/sim/overview_camera/cmd',
  type: 'geometry_msgs/Twist',
  intervalMs: 50,
  degPerPixel: 0.5,
  panMPerPixel: 0.01,
  zoomStep: 0.25,
  pitchMinDeg: -20,
  pitchMaxDeg: 40,
  zoomLimit: 0.5,
  panLimitM: 1,
};

describe('OrbitView', () => {
  it('끌면 회전하고 위아래 각도는 범위를 넘지 않는다', () => {
    expect(rotate(HOME_VIEW, 20, 20, CONFIG)).toMatchObject({ yawDeg: 10, pitchDeg: 10 });
    expect(rotate(HOME_VIEW, 0, 1000, CONFIG).pitchDeg).toBe(40);
    expect(rotate(HOME_VIEW, 0, -1000, CONFIG).pitchDeg).toBe(-20);
  });

  it('좌우 회전은 -180~180 안에서 돈다', () => {
    expect(rotate(HOME_VIEW, 400, 0, CONFIG).yawDeg).toBe(-160);
    expect(rotate(HOME_VIEW, -400, 0, CONFIG).yawDeg).toBe(160);
  });

  it('이동과 확대도 범위를 넘지 않는다', () => {
    expect(pan(HOME_VIEW, 50, 50, CONFIG)).toMatchObject({ panRightM: -0.5, panUpM: 0.5 });
    expect(pan(HOME_VIEW, -1000, 1000, CONFIG)).toMatchObject({ panRightM: 1, panUpM: 1 });
    expect(zoom(HOME_VIEW, -120, CONFIG).zoom).toBe(0.25);
    expect(zoom(zoom(zoom(HOME_VIEW, 3, CONFIG), 3, CONFIG), 3, CONFIG).zoom).toBe(-0.5);
  });

  it('Twist 의 정해진 자리에 담는다', () => {
    expect(toTwist({ yawDeg: 1, pitchDeg: 2, zoom: 3, panRightM: 4, panUpM: 5 })).toEqual({
      linear: { x: 3, y: 4, z: 5 },
      angular: { x: 0, y: 2, z: 1 },
    });
  });
});

function setup(config: UnityCameraConfig = CONFIG) {
  const channel = new FakeChannel();
  const timers = new FakeTimers();
  const client = new RosbridgeClient(() => channel, 2000, new FakeTimers());
  const control = new CameraControl(config, client, timers);
  client.start();
  channel.handlers.onOpen();
  const published = () => channel.sent.filter((packet) => packet.op === 'publish');
  const elapse = () => timers.pending.shift()?.task();
  return { channel, control, published, elapse };
}

describe('CameraControl', () => {
  it('간격 안의 조작은 모았다가 마지막 값만 보낸다', () => {
    const { control, published, elapse } = setup();
    control.rotate(10, 0);
    control.rotate(10, 0);
    control.rotate(10, 0);
    expect(published()).toHaveLength(1);
    elapse();
    expect(published()).toHaveLength(2);
    expect(published()[1].msg).toMatchObject({ angular: { z: 15 } });
    elapse();
    expect(published()).toHaveLength(2);
  });

  it('초기 시점은 모두 0 을 보낸다', () => {
    const { control, published, elapse } = setup();
    control.rotate(10, 10);
    elapse();
    control.reset();
    expect(published().at(-1)?.msg).toEqual(toTwist(HOME_VIEW));
  });

  it('꺼져 있으면 아무것도 보내지 않는다', () => {
    const { channel, control } = setup({ ...CONFIG, enabled: false });
    control.rotate(10, 10);
    expect(channel.sent).toEqual([]);
  });
});
