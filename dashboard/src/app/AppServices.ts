import { loadConfig, type AppConfig } from '../config/env';
import { SimulationEngine } from '../features/live';
import { LlmService } from '../features/llm';
import { ThemePalette } from '../shared/theme/ThemePalette';

/** 앱 전체에서 한 번만 만드는 서비스 묶음(조립 지점) */
export class AppServices {
  readonly palette: ThemePalette;
  readonly engine: SimulationEngine;
  readonly llm: LlmService;

  constructor(readonly config: AppConfig = loadConfig()) {
    this.palette = new ThemePalette();
    this.engine = new SimulationEngine();
    this.llm = new LlmService(config);
  }

  dispose(): void {
    this.engine.stop();
    this.palette.dispose();
  }
}
