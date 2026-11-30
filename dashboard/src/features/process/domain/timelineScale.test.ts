import { describe, expect, it } from 'vitest';
import type { TimelineBlock } from './timeline';
import { spacedTicks, timelineScale } from './timelineScale';

const block = (startS: number, endS: number): TimelineBlock => ({ round: 1, step: 3, status: 'done', startS, endS });
const width = (scale: (s: number) => number, { startS, endS }: TimelineBlock) => scale(endS) - scale(startS);

describe('timelineScale', () => {
  // 30분짜리 단계 뒤에 10초짜리 단계 셋
  const blocks = [block(0, 1800), block(1800, 1810), block(1810, 1820), block(1820, 1830)];
  const scale = timelineScale({ axisS: 1920, lanes: { fr5: blocks, limo: [] } });

  it('긴 단계가 있어도 짧은 단계가 보이는 너비를 갖는다', () => {
    blocks.slice(1).forEach((short) => expect(width(scale, short)).toBeGreaterThan(4));
  });

  it('긴 단계가 여전히 가장 넓고, 순서와 양 끝은 그대로', () => {
    expect(width(scale, blocks[0]!)).toBeGreaterThan(width(scale, blocks[1]!) * 5);
    expect(scale(0)).toBe(0);
    expect(scale(1920)).toBeCloseTo(100);
    expect(scale(900)).toBeLessThan(scale(1800));
  });

  it('두 줄의 같은 시각은 같은 위치', () => {
    const both = timelineScale({ axisS: 960, lanes: { fr5: [block(0, 10)], limo: [block(10, 20)] } });

    expect(width(both, block(0, 10))).toBeCloseTo(width(both, block(10, 20)));
  });

  it('막대가 없으면 시간에 비례', () => {
    expect(timelineScale({ axisS: 960, lanes: { fr5: [], limo: [] } })(480)).toBeCloseTo(50);
  });

  it('겹칠 만큼 가까운 눈금은 뺀다', () => {
    const shown = spacedTicks([0, 600, 1200, 1800], (s) => (s <= 600 ? s / 600 : 1 + (s - 600) / 100));

    expect(shown).toEqual([0, 1200, 1800]);
  });
});
