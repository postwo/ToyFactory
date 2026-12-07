import { createServiceContext } from '../../../shared/hooks/createServiceContext';
import { useStore } from '../../../shared/hooks/useStore';
import type { VoiceService } from '../service/VoiceService';
import type { VoiceState } from '../service/VoiceState';

export const [VoiceProvider, useVoice] = createServiceContext<VoiceService>('VoiceService');

export function useVoiceState(): VoiceState {
  return useStore(useVoice().store);
}
