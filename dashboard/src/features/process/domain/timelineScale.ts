import type { TimelineLayout } from './timeline';

/** 막대 하나가 차지하는 최소 몫(가로축 전체 시간에 대한 비율) */
export const MIN_SHARE = 0.12;

/** 시작부터의 초를 가로 위치(%)로 바꿉니다. */
export type TimelineScale = (seconds: number) => number;

/**
 * 시간에 그대로 비례해 그리면 한 단계가 길 때 나머지가 보이지 않습니다.
 * 막대가 있는 짧은 구간은 최소 너비까지 넓히고, 두 줄이 어긋나지 않게 모두 같은 눈금을 씁니다.
 */
export function timelineScale({ axisS, lanes }: Pick<TimelineLayout, 'axisS' | 'lanes'>): TimelineScale {
  const blocks = [...lanes.fr5, ...lanes.limo];
  const cuts = [...new Set([0, axisS, ...blocks.flatMap((block) => [block.startS, block.endS])])]
    .filter((cut) => cut >= 0 && cut <= axisS)
    .sort((a, b) => a - b);
  const spans = cuts.slice(1).map((end, i) => {
    const start = cuts[i]!;
    const used = blocks.some((block) => block.startS < end && block.endS > start);
    return { start, end, weight: used ? Math.max(end - start, axisS * MIN_SHARE) : end - start };
  });
  const total = spans.reduce((sum, span) => sum + span.weight, 0);

  return (seconds) => {
    let before = 0;
    for (const { start, end, weight } of spans) {
      if (seconds <= end) return ((before + (weight * Math.max(0, seconds - start)) / (end - start)) / total) * 100;
      before += weight;
    }
    return 100;
  };
}

/** 앞 눈금과 너무 가까운 눈금은 글자가 겹치므로 뺍니다. */
export function spacedTicks(ticksS: readonly number[], scale: TimelineScale, minGap = 4): number[] {
  return ticksS.reduce<number[]>((shown, tick) => {
    const last = shown[shown.length - 1];
    return last === undefined || scale(tick) - scale(last) >= minGap ? [...shown, tick] : shown;
  }, []);
}
