import { useSyncExternalStore } from 'react';

/** auto 는 운영체제 설정을 따릅니다. */
export type ThemeMode = 'auto' | 'light' | 'dark';

export const THEME_LABEL: Readonly<Record<ThemeMode, string>> = { auto: '시스템', light: '라이트', dark: '다크' };

const NEXT: Readonly<Record<ThemeMode, ThemeMode>> = { auto: 'light', light: 'dark', dark: 'auto' };
const KEY = 'tf-theme';

const isMode = (value: unknown): value is ThemeMode => value === 'auto' || value === 'light' || value === 'dark';

function read(): ThemeMode {
  try {
    const saved = window.localStorage.getItem(KEY);
    return isMode(saved) ? saved : 'auto';
  } catch {
    return 'auto';
  }
}

let mode: ThemeMode = typeof window === 'undefined' ? 'auto' : read();
const listeners = new Set<() => void>();

/** <html data-theme> 로 고정하고, auto 면 속성을 지워 tokens.css 의 미디어 쿼리가 고르게 합니다. */
function apply(): void {
  const root = document.documentElement;
  if (mode === 'auto') root.removeAttribute('data-theme');
  else root.setAttribute('data-theme', mode);
}

if (typeof document !== 'undefined') apply();

export function cycleTheme(): void {
  mode = NEXT[mode];
  apply();
  try {
    window.localStorage.setItem(KEY, mode);
  } catch {
    /* 저장할 수 없는 환경은 이번 화면에서만 바꿉니다. */
  }
  listeners.forEach((listener) => listener());
}

export function useThemeMode(): ThemeMode {
  return useSyncExternalStore(
    (listener) => {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    () => mode,
    () => 'auto',
  );
}
