import { loadConfig, type AppConfig } from '../config/env';
import {
  CameraControl, CompressedImageParser, PoseStampedParser, PoseTracker, SAMPLE_SCENE_LAYOUT, SimulationEngine, UnityLink, UnityTopDownMapper,
  VideoFeed, type PlanServices,
} from '../features/live';
import { LlmService } from '../features/llm';
import { RosbridgeClient, WebSocketChannel } from '../shared/rosbridge';
import { ThemePalette } from '../shared/theme/ThemePalette';

/** 앱 전체에서 한 번만 만드는 서비스 묶음(조립 지점) */
export class AppServices {
  readonly palette: ThemePalette;
  readonly unityVideo: VideoFeed;
  readonly unityCamera: CameraControl;
  readonly plan: PlanServices;
  private readonly unityPose: UnityLink;
  readonly engine: SimulationEngine;
  private readonly rosbridge: RosbridgeClient;
  readonly llm: LlmService;

  constructor(readonly config: AppConfig = loadConfig()) {
    this.palette = new ThemePalette();
    const unity = config.unity;
    // 위치, 영상, 카메라 조절은 rosbridge 연결 하나를 나눠 씁니다. 연결의 시작과 종료는 여기서만 합니다.
    this.rosbridge = new RosbridgeClient(() => new WebSocketChannel(unity.rosbridgeUrl), unity.reconnectMs);
    this.engine = new SimulationEngine();
    this.unityVideo = new VideoFeed(config.unityVideo, this.rosbridge, new CompressedImageParser());
    this.unityVideo.start();
    this.unityCamera = new CameraControl(config.unityCamera, this.rosbridge);
    this.unityPose = new UnityLink(unity, this.rosbridge, new PoseStampedParser(), new UnityTopDownMapper(), new PoseTracker(unity));
    this.unityPose.start();
    this.plan = { pose: this.unityPose, layout: SAMPLE_SCENE_LAYOUT };
    if (unity.enabled) this.rosbridge.start();
    this.llm = new LlmService(config);
  }

  dispose(): void {
    this.engine.stop();
    this.unityVideo.dispose();
    this.unityCamera.dispose();
    this.unityPose.dispose();
    this.rosbridge.stop();
    this.palette.dispose();
  }
}
