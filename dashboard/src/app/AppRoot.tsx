import { CameraControlProvider, RobotCamerasProvider, VideoFeedProvider } from '../features/live';
import { LlmProvider } from '../features/llm';
import { ProcessProvider } from '../features/process';
import { ReplayProvider } from '../features/replay';
import { VoiceProvider } from '../features/voice';
import { useStore } from '../shared/hooks/useStore';
import { PaletteProvider } from '../shared/theme/PaletteContext';
import { App } from './App';
import { ConnectionMonitorProvider } from './ConnectionContext';
import type { AppServices } from './AppServices';

/** 재현 중이면 공정 화면과 로봇 카메라를 녹화 쪽으로 바꿔 끼웁니다. */
function Screen({ services }: { readonly services: AppServices }) {
  const replay = useStore(services.replay.controller.state).view;
  return (
    <ProcessProvider value={replay?.process ?? services.process}>
      <RobotCamerasProvider value={replay?.cameras ?? services.robotCameras}>
        <App />
      </RobotCamerasProvider>
    </ProcessProvider>
  );
}

/** 서비스 묶음을 각 기능 패키지의 Provider 로 내려줍니다. */
export function AppRoot({ services }: { readonly services: AppServices }) {
  return (
    <PaletteProvider value={services.palette}>
      <ReplayProvider value={services.replay}>
        <VideoFeedProvider value={services.unityVideo}>
          <CameraControlProvider value={services.unityCamera}>
            <LlmProvider value={services.llm}>
              <VoiceProvider value={services.voice}>
                <ConnectionMonitorProvider value={services.connections}>
                  <Screen services={services} />
                </ConnectionMonitorProvider>
              </VoiceProvider>
            </LlmProvider>
          </CameraControlProvider>
        </VideoFeedProvider>
      </ReplayProvider>
    </PaletteProvider>
  );
}
