import { createServiceContext } from '../../../shared/hooks/createServiceContext';
import { useStore } from '../../../shared/hooks/useStore';
import type { LlmService, LlmState } from '../service/LlmService';

export const [LlmProvider, useLlm] = createServiceContext<LlmService>('LlmService');

export function useLlmState(): LlmState {
  return useStore(useLlm().store);
}
