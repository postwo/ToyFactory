import { loadConfig, type AppConfig, type VideoConfig } from '../config/env';
import { CameraControl, CompressedImageParser, VideoFeed, ViewModeControl, type RobotCamera } from '../features/live';
import { AiServerClient, LlmService } from '../features/llm';
import { BrowserMicrophone, createSpeaker, OrderClient, ProcessRobotControl, VoiceAiClient, VoiceService } from '../features/voice';
import { tabStorage } from '../shared/lib/SessionSaved';
import { browserTimers } from '../shared/rosbridge';
import { createProcessServices, MainServerClient, type ProcessServices } from '../features/process';
import { RosbridgeClient, WebSocketChannel } from '../shared/rosbridge';
import { ThemePalette } from '../shared/theme/ThemePalette';
import { ConnectionMonitor } from './ConnectionMonitor';
import { CAMERAS, createReplayServices } from './replayServices';

/** 앱 전체에서 한 번만 만드는 서비스 묶음(조립 지점) */
export class AppServices {
  readonly palette: ThemePalette;
  readonly unityVideo: VideoFeed;
  readonly unityCamera: CameraControl;
  readonly robotCameras: readonly RobotCamera[];
  readonly process: ProcessServices;
  readonly replay: ReturnType<typeof createReplayServices>;
  private readonly rosbridge: RosbridgeClient;
  readonly llm: LlmService;
  readonly voice: VoiceService;
  readonly connections: ConnectionMonitor;

  constructor(readonly config: AppConfig = loadConfig(), search: string = window.location.search) {
    this.palette = new ThemePalette();
    const rosbridge = config.rosbridge;
    // 영상·카메라 조절·공정 신호는 rosbridge 연결 하나를 나눠 씁니다. 연결의 시작과 종료는 여기서만 합니다.
    this.rosbridge = new RosbridgeClient(() => new WebSocketChannel(rosbridge.url), rosbridge.reconnectMs);
    this.unityVideo = new VideoFeed(config.unityVideo, this.rosbridge, new CompressedImageParser());
    this.unityVideo.start();
    this.unityCamera = new CameraControl(config.unityCamera, this.rosbridge);
    // 화면 위에서부터의 순서
    this.robotCameras = CAMERAS.map(({ id, title, config: key }) => this.createCamera(id, title, config[key]));
    this.process = createProcessServices({ config: config.process, rosbridge: this.rosbridge, search, storage: tabStorage() });
    this.replay = createReplayServices(config, this.process, this.rosbridge);
    // 첫 사건부터 녹화하려면 공정보다 먼저 시작합니다.
    this.replay.recorder.start();
    this.process.start();
    if (rosbridge.enabled) this.rosbridge.start();
    this.llm = new LlmService(config);
    const voiceAi = new VoiceAiClient(config.aiServer);
    this.voice = new VoiceService(
      voiceAi,
      new OrderClient(config.process.mainServerPath, config.process.requestTimeoutMs),
      new ProcessRobotControl(this.process),
      config.voice,
      browserTimers,
      undefined,
      new BrowserMicrophone(config.voice.activity),
      createSpeaker(config.voice.speech, voiceAi),
      new AiServerClient(() => config.aiServer.host, config.aiServer, config.analysis.probeTimeoutMs),
      tabStorage(),
    );
    // 상단 바 연결 요약: AI 서버 주소는 LLM 분석 탭에서 바꾼 값을 따릅니다.
    const mainServer = new MainServerClient(config.process.mainServerPath, config.process.requestTimeoutMs);
    const aiServer = new AiServerClient(() => this.llm.store.getSnapshot().settings.aiServerHost, config.aiServer, config.analysis.probeTimeoutMs);
    this.connections = new ConnectionMonitor({ main: () => mainServer.status(), ai: () => aiServer.health() }, browserTimers);
    this.connections.start();
  }

  private createCamera(id: string, title: string, settings: VideoConfig): RobotCamera {
    const feed = new VideoFeed(settings, this.rosbridge, new CompressedImageParser());
    feed.start();
    // 모드 버튼은 인식 화면을 내보내는 FR5 칸에만 둡니다.
    return id === 'fr5' && settings.enabled ? { id, title, feed, modes: new ViewModeControl(this.rosbridge) } : { id, title, feed };
  }

  dispose(): void {
    this.connections.dispose();
    this.replay.controller.exit();
    this.replay.recorder.stop();
    this.process.dispose();
    this.unityVideo.dispose();
    this.unityCamera.dispose();
    this.robotCameras.forEach((camera) => {
      camera.modes?.dispose();
      camera.feed.dispose();
    });
    this.rosbridge.stop();
    this.palette.dispose();
  }
}
