export const COLOR_TOKENS = [
  'paper', 'sheet', 'sunk', 'ink', 'ink-2', 'ink-3', 'rule', 'rule-2', 'tape', 'safety', 'kraft', 'kraft-2',
  'go', 'wait', 'alert', 'fault', 'manual', 'hold', 'on',
] as const;

export type ColorToken = (typeof COLOR_TOKENS)[number];
/** 토큰 이름이거나 그대로 쓸 CSS 색 문자열 */
export type Paint = ColorToken | (string & {});
export type FontFamily = 'mono' | 'sans';

/**
 * CSS 사용자 정의 속성(--ink 등)을 읽어 캔버스에서 쓸 수 있게 보관합니다.
 * 시스템 다크 모드나 data-theme 이 바뀌면 다시 읽습니다.
 */
export class ThemePalette {
  private readonly colors = new Map<string, string>();
  private readonly fonts = new Map<FontFamily, string>();
  private readonly media: MediaQueryList;
  private readonly observer: MutationObserver;

  constructor(private readonly root: HTMLElement = document.documentElement) {
    this.refresh();
    this.media = window.matchMedia('(prefers-color-scheme: dark)');
    this.media.addEventListener('change', this.refresh);
    this.observer = new MutationObserver(this.refresh);
    this.observer.observe(root, { attributes: true, attributeFilter: ['data-theme'] });
  }

  color(paint: Paint): string {
    return this.colors.get(paint) ?? paint;
  }

  alpha(paint: Paint, a: number): string {
    const hex = this.color(paint);
    if (!hex.startsWith('#')) return hex;
    const rgb = hex.length === 4
      ? hex.slice(1).split('').map((x) => parseInt(x + x, 16))
      : [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
    return `rgba(${rgb[0]},${rgb[1]},${rgb[2]},${a})`;
  }

  font(weight: number, size: number, family: FontFamily): string {
    return `${weight} ${size}px ${this.fonts.get(family) ?? family}`;
  }

  dispose(): void {
    this.media.removeEventListener('change', this.refresh);
    this.observer.disconnect();
  }

  private readonly refresh = (): void => {
    const styles = getComputedStyle(this.root);
    COLOR_TOKENS.forEach((token) => this.colors.set(token, styles.getPropertyValue(`--${token}`).trim()));
    (['mono', 'sans'] as const).forEach((family) => this.fonts.set(family, styles.getPropertyValue(`--${family}`).trim()));
  };
}
