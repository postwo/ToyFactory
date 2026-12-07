export type Vec2 = readonly [number, number];

export const lerp = (a: number, b: number, f: number): number => a + (b - a) * f;

export const lerpVec = (a: Vec2, b: Vec2, f: number): Vec2 => [lerp(a[0], b[0], f), lerp(a[1], b[1], f)];

export const clamp = (value: number, lo: number, hi: number): number => Math.max(lo, Math.min(hi, value));

export const ease = (f: number): number => (f < 0.5 ? 2 * f * f : 1 - Math.pow(-2 * f + 2, 2) / 2);

export const toDegrees = (rad: number): number => (rad * 180) / Math.PI;

export const distance = (a: Vec2, b: Vec2): number => Math.hypot(a[0] - b[0], a[1] - b[1]);

export const signed = (value: number, digits: number): string => (value >= 0 ? '+' : '') + value.toFixed(digits);

export function formatClock(seconds: number): string {
  const m = Math.floor(seconds / 60);
  const s = seconds - m * 60;
  return `${m < 10 ? '0' : ''}${m}:${s < 10 ? '0' : ''}${s.toFixed(1)}`;
}

export const sleep = (ms: number): Promise<void> => new Promise((resolve) => setTimeout(resolve, ms));
