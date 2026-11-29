import { describe, expect, it } from 'vitest';
import example from '../../.env.example?raw';
import { EnvReader, loadConfig } from './env';

const entries = example
  .split(/\r?\n/)
  .filter((line) => line.includes('=') && !line.startsWith('#'))
  .map((line) => [line.slice(0, line.indexOf('=')), line.slice(line.indexOf('=') + 1)]);

describe('loadConfig', () => {
  const config = loadConfig(new EnvReader(Object.fromEntries(entries)));

  it('.env.example 만으로 설정을 읽을 수 있다', () => {
    expect(config.limoCamera.topic).toBe('/limo/camera/image_raw/compressed');
    expect(config.fr5Camera.topic).toBe('/fr5/real/camera/image_raw/compressed');
  });

  it('공정 관제 설정이 없는 예전 .env 도 기본값으로 읽는다', () => {
    const old = Object.fromEntries(entries.filter(([key]) =>
      !/STATE_EVENT|OPERATOR_COMMAND|CARD_ORDER|ODOMETRY|JOINT_STATES|COMMAND_TIMEOUT|MAIN_SERVER/.test(key!)));

    expect(loadConfig(new EnvReader(old)).process).toEqual(config.process);
  });

  it('로봇 카메라는 토픽과 FR5 의 받는 간격 말고는 전체 보기 영상과 같다', () => {
    expect({ ...config.limoCamera, topic: config.unityVideo.topic }).toEqual(config.unityVideo);
    const { topic, throttleMs } = config.unityVideo;
    expect({ ...config.fr5Camera, topic, throttleMs }).toEqual(config.unityVideo);
  });

  it('FR5 영상은 설정이 없어도 간격을 두고 받는다', () => {
    const old = Object.fromEntries(entries.filter(([key]) => key !== 'VITE_FR5_CAMERA_THROTTLE_MS'));

    expect(loadConfig(new EnvReader(old)).fr5Camera.throttleMs).toBe(200);
  });
});
