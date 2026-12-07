import { describe, expect, it } from 'vitest';
import example from '../../.env.example?raw';
import { yamlToEnv } from '../../config/yamlEnv';
import { EnvReader, loadConfig } from './env';

const yamlFiles = import.meta.glob<string>('../../config/*.yaml', { query: '?raw', import: 'default', eager: true });

const exampleEntries = example
  .split(/\r?\n/)
  .filter((line) => line.includes('=') && !line.startsWith('#'))
  .map((line): [string, string] => [line.slice(0, line.indexOf('=')), line.slice(line.indexOf('=') + 1)]);
// 실행할 때처럼 YAML 을 기본값으로 두고 .env 가 덮어씁니다.
const entries = Object.entries({ ...yamlToEnv(yamlFiles), ...Object.fromEntries(exampleEntries) });

describe('loadConfig', () => {
  const exampleEnv: Record<string, string> = Object.fromEntries(entries);
  const config = loadConfig(new EnvReader(exampleEnv));

  it('.env.example 과 config/*.yaml 만으로 설정을 읽을 수 있다', () => {
    expect(config.limoCamera.topic).toBe('/limo/camera/image_raw/compressed');
    expect(config.webcamCamera.topic).toBe('/kitting/webcam/compressed');
    expect(config.fr5Camera.topic).toBe('/kitting/workbox_view/compressed');
    // fps 는 화면에 띄우는 영상 그대로 셉니다.
    expect(config.process.cameraFrameTopic).toBe(config.fr5Camera.topic);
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

  it('Unity 연동을 꺼도 로봇 카메라만 켤 수 있다', () => {
    const robotOnly = loadConfig(
      new EnvReader({ ...exampleEnv, VITE_UNITY_LINK_ENABLED: 'false', VITE_ROBOT_CAMERA_ENABLED: 'true' }),
    );
    expect(robotOnly.fr5Camera.enabled).toBe(true);
    expect(robotOnly.limoCamera.enabled).toBe(true);
    expect(robotOnly.unityVideo.enabled).toBe(false);
    expect(robotOnly.rosbridge.enabled).toBe(true);
    expect(robotOnly.rosbridge.url).toBe(exampleEnv.VITE_ROSBRIDGE_URL);
  });

  it('VITE_ROBOT_CAMERA_ENABLED 가 비어 있으면 Unity 연동 값을 따른다', () => {
    const followUnity = loadConfig(new EnvReader({ ...exampleEnv, VITE_UNITY_LINK_ENABLED: 'true' }));
    expect(followUnity.fr5Camera.enabled).toBe(true);
  });
});
