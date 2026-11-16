import { useMemo } from 'react';
import type { CanvasRenderer } from '../../../shared/canvas/CanvasRenderer';
import { createServiceContext } from '../../../shared/hooks/createServiceContext';
import { useStore } from '../../../shared/hooks/useStore';
import type { ThemePalette } from '../../../shared/theme/ThemePalette';
import { usePalette } from '../../../shared/theme/PaletteContext';
import type { SimulationEngine } from '../engine/SimulationEngine';
import type { LiveSnapshot } from '../presentation/types';

export const [EngineProvider, useEngine] = createServiceContext<SimulationEngine>('SimulationEngine');

export function useLiveSnapshot(): LiveSnapshot {
  return useStore(useEngine().live);
}

/** 테마 팔레트로 렌더러를 한 번만 만듭니다. */
export function useRenderer<S>(Renderer: new (palette: ThemePalette) => CanvasRenderer<S>): CanvasRenderer<S> {
  const palette = usePalette();
  return useMemo(() => new Renderer(palette), [Renderer, palette]);
}
