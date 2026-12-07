import type { AppConfig, VideoConfig } from '../config/env';
import { CompressedImageParser, VideoFeed, type RobotCamera } from '../features/live';
import { createProcessServices, receptionTopics, type ProcessServices } from '../features/process';
import {
  CAMERA_INTERVAL_MS, IndexedDbRunStore, MemoryRunStore, RECORD_INTERVAL_MS, Recorder, ReplayController,
  ReplayPublisher, ReplaySource, type RecordTopic, type ReplayRoute, type RunStore, type SessionFactory,
} from '../features/replay';
import type { TopicSink } from '../shared/rosbridge';

/** 화면이 보는 것. 실시간과 재현이 같은 모양이라 화면 코드는 어느 쪽인지 따로 알 필요가 없습니다. */
export interface ProcessScreen {
  readonly process: ProcessServices;
  readonly cameras: readonly RobotCamera[];
}

export const CAMERAS = [
  { id: 'fr5', title: 'FR5 카메라', config: 'fr5Camera' },
  { id: 'webcam', title: '웹캠', config: 'webcamCamera' },
  { id: 'limo', title: 'LIMO 카메라', config: 'limoCamera' },
] as const;

/** 사건 토픽은 공정 저장소에서 받아 녹화하므로 넣지 않습니다. */
function recordTopics(config: AppConfig): RecordTopic[] {
  const {
    commandTopic: command, jointStatesTopic: jointStates, odometryTopic: odometry, lineErrorTopic: lineError,
  } = config.process;
  return [
    ...receptionTopics({ command, jointStates, odometry, lineError })
      .map(({ name, type }) => ({ topic: name, type, minIntervalMs: RECORD_INTERVAL_MS })),
    { topic: config.process.cardTopic, type: 'glr_interfaces/CardOrder', minIntervalMs: 0 },
    { topic: config.process.twinTopic, type: 'std_msgs/String', minIntervalMs: 0 },
    { topic: config.process.cameraHealthTopic, type: 'glr_interfaces/Health', minIntervalMs: 0 },
    { topic: config.process.cameraFrameTopic, type: 'sensor_msgs/CompressedImage', minIntervalMs: 0, timeOnly: true },
    // 카메라는 LIMO 만 남깁니다. Unity 화면은 재현 때 Unity 가 다시 그립니다.
    { topic: config.limoCamera.topic, type: config.limoCamera.type, minIntervalMs: CAMERA_INTERVAL_MS },
  ];
}

/** Unity 입력 세 개만 다시 보냅니다. */
function replayRoutes(config: AppConfig): ReplayRoute[] {
  return [
    { from: config.process.jointStatesTopic, to: '/replay/fr5/joint_states', type: 'sensor_msgs/JointState' },
    { from: '/fr5/gripper_position', to: '/replay/fr5/gripper_position', type: 'std_msgs/Float32' },
    {
      from: config.process.odometryTopic, to: '/replay/odometry/filtered', type: 'nav_msgs/Odometry',
      originTo: '/replay/odometry/origin',
    },
  ];
}

function replaySession(config: AppConfig, live: ProcessServices): SessionFactory<ProcessScreen> {
  return (source, clock, timers) => {
    const process = createProcessServices({ config: config.process, rosbridge: source, search: '', clock, timers, replay: true });
    const cameras = CAMERAS.map(({ id, title, config: key }) => {
      const settings: VideoConfig = { ...config[key], enabled: true };
      const feed = new VideoFeed(settings, source, new CompressedImageParser(), () => clock.now(), timers);
      feed.start();
      return { id, title, feed };
    });
    process.start();
    return {
      // 비상 정지와 정지 확인은 재현 중에도 실제 로봇을 봅니다.
      view: { process: { ...process, safety: live.safety, motion: live.motion, liveStore: live.store }, cameras },
      dispose() {
        process.dispose();
        cameras.forEach((camera) => camera.feed.dispose());
      },
    };
  };
}

export function createReplayServices(config: AppConfig, live: ProcessServices, rosbridge: TopicSink) {
  const demo = live.demo !== null;
  // 데모의 가짜 기록은 저장하지 않고, 가짜 값을 Unity 로 보내지도 않습니다.
  const store: RunStore = demo || typeof indexedDB === 'undefined' ? new MemoryRunStore() : new IndexedDbRunStore();
  const recorder = new Recorder({
    source: live.transport, process: live.store, topics: recordTopics(config),
    stateTopic: config.process.stateTopic, cardTopic: config.process.cardTopic, store,
  });
  const publisher = new ReplayPublisher(demo ? new ReplaySource() : rosbridge, replayRoutes(config));
  const controller = new ReplayController<ProcessScreen>({
    store, recorder, publisher, createSession: replaySession(config, live),
  });
  return { recorder, controller };
}
