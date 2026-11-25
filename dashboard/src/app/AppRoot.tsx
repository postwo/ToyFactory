import { EngineProvider, VideoFeedProvider } from '../features/live';
import { LlmProvider } from '../features/llm';
import { PaletteProvider } from '../shared/theme/PaletteContext';
import { App } from './App';
import type { AppServices } from './AppServices';

/** 서비스 묶음을 각 기능 패키지의 Provider 로 내려줍니다. */
export function AppRoot({ services }: { readonly services: AppServices }) {
  return (
    <PaletteProvider value={services.palette}>
      <EngineProvider value={services.engine}>
        <VideoFeedProvider value={services.unityVideo}>
          <LlmProvider value={services.llm}>
            <App />
          </LlmProvider>
        </VideoFeedProvider>
      </EngineProvider>
    </PaletteProvider>
  );
}
