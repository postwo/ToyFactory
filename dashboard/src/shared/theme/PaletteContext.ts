import { createServiceContext } from '../hooks/createServiceContext';
import type { ThemePalette } from './ThemePalette';

export const [PaletteProvider, usePalette] = createServiceContext<ThemePalette>('ThemePalette');
