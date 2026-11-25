import { createServiceContext } from '../../../shared/hooks/createServiceContext';
import { useStore } from '../../../shared/hooks/useStore';
import type { SimulationEngine } from '../engine/SimulationEngine';
import type { LiveSnapshot } from '../presentation/types';

export const [EngineProvider, useEngine] = createServiceContext<SimulationEngine>('SimulationEngine');

export function useLiveSnapshot(): LiveSnapshot {
  return useStore(useEngine().live);
}
