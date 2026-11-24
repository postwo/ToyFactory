import { loadConfig, type AppConfig } from '../config/env';
import { CoordinateMapper, PoseStampedParser, PoseTracker, SimulationEngine, UnityLink } from '../features/live';
import { LlmService } from '../features/llm';
import { RosbridgeClient, WebSocketChannel } from '../shared/rosbridge';
import { ThemePalette } from '../shared/theme/ThemePalette';

/** 앱 전체에서 한 번만 만드는 서비스 묶음(조립 지점) */
export class AppServices {
  readonly palette: ThemePalette;
  readonly unityLink: UnityLink;
  readonly engine: SimulationEngine;
  readonly llm: LlmService;

  constructor(readonly config: AppConfig = loadConfig()) {
    this.palette = new ThemePalette();
    const unity = config.unity;
    this.unityLink = new UnityLink(
      unity,
      new RosbridgeClient(() => new WebSocketChannel(unity.rosbridgeUrl), unity.reconnectMs),
      new PoseStampedParser(),
      new CoordinateMapper(unity),
      new PoseTracker(unity),
    );
    this.engine = new SimulationEngine(this.unityLink);
    this.unityLink.start();
    this.llm = new LlmService(config);
  }

  dispose(): void {
    this.engine.stop();
    this.unityLink.dispose();
    this.palette.dispose();
  }
}
