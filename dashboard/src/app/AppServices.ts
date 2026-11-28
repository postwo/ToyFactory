import { loadConfig, type AppConfig, type UnityVideoConfig } from '../config/env';
import { CameraControl, CompressedImageParser, VideoFeed, type RobotCamera } from '../features/live';
import { LlmService } from '../features/llm';
import { createProcessServices, type ProcessServices } from '../features/process';
import { RosbridgeClient, WebSocketChannel } from '../shared/rosbridge';
import { ThemePalette } from '../shared/theme/ThemePalette';

/** 앱 전체에서 한 번만 만드는 서비스 묶음(조립 지점) */
export class AppServices {
  readonly palette: ThemePalette;
  readonly unityVideo: VideoFeed;
  readonly unityCamera: CameraControl;
  readonly robotCameras: readonly RobotCamera[];
  readonly process: ProcessServices;
  private readonly rosbridge: RosbridgeClient;
  readonly llm: LlmService;

  constructor(readonly config: AppConfig = loadConfig(), search: string = window.location.search) {
    this.palette = new ThemePalette();
    const unity = config.unity;
    // 영상·카메라 조절·공정 신호는 rosbridge 연결 하나를 나눠 씁니다. 연결의 시작과 종료는 여기서만 합니다.
    this.rosbridge = new RosbridgeClient(() => new WebSocketChannel(unity.rosbridgeUrl), unity.reconnectMs);
    this.unityVideo = new VideoFeed(config.unityVideo, this.rosbridge, new CompressedImageParser());
    this.unityVideo.start();
    this.unityCamera = new CameraControl(config.unityCamera, this.rosbridge);
    // 화면 위에서부터의 순서
    this.robotCameras = [
      this.createCamera('fr5', 'FR5 손목 카메라', config.fr5Camera),
      this.createCamera('limo', 'LIMO 카메라', config.limoCamera),
    ];
    this.process = createProcessServices({ config: config.process, rosbridge: this.rosbridge, search });
    this.process.start();
    if (unity.enabled) this.rosbridge.start();
    this.llm = new LlmService(config);
  }

  private createCamera(id: string, title: string, settings: UnityVideoConfig): RobotCamera {
    const feed = new VideoFeed(settings, this.rosbridge, new CompressedImageParser());
    feed.start();
    return { id, title, feed };
  }

  dispose(): void {
    this.process.dispose();
    this.unityVideo.dispose();
    this.unityCamera.dispose();
    this.robotCameras.forEach((camera) => camera.feed.dispose());
    this.rosbridge.stop();
    this.palette.dispose();
  }
}
