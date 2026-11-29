import { describe, expect, it } from 'vitest';
import { formatTime } from './time';

describe('formatTime', () => {
  it('지역 시간으로 YYYY-MM-DD HH:MM:SS', () => {
    const d = new Date(2026, 10, 29, 20, 11, 41);
    expect(formatTime(d.toISOString())).toBe('2026-11-29 20:11:41');
  });
  it('값이 없거나 이상하면 빈 글', () => {
    expect(formatTime(null)).toBe('');
    expect(formatTime('nope')).toBe('');
  });
});
