import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { judgeTwin, parseTwinMetrics, type TwinSample } from '../domain/twin';
import { DEMO_TWINS, type DemoTwinName } from '../service/demo';
import { trendSegments, TwinView } from './TwinPanel';

const sampleOf = (name: DemoTwinName): TwinSample => ({
  metrics: parseTwinMetrics({ data: JSON.stringify(DEMO_TWINS[name]) })!,
  receivedAt: 0,
});

const render = (sample: TwinSample | null, now = 0) => renderToStaticMarkup(
  <TwinView now={now} sample={sample} verdict={judgeTwin(sample, now)} latency={[]} jointError={[]} />,
);

describe('trendSegments', () => {
  it('기준값은 가운데, 지금은 오른쪽 끝', () => {
    expect(trendSegments([{ time: 60_000, value: 100 }], 60_000, 100)).toEqual(['100.0,15.0 100.0,15.0']);
  });

  it('빈 값과 긴 공백에서 선을 끊는다', () => {
    const points = [
      { time: 0, value: 0 }, { time: 500, value: null }, { time: 1000, value: 0 }, { time: 10_000, value: 0 },
    ];

    expect(trendSegments(points, 60_000, 100)).toHaveLength(3);
  });

  it('범위를 넘는 값은 그래프 안에 둔다', () => {
    expect(trendSegments([{ time: 0, value: 999 }], 0, 100)[0]).toContain(',0.0');
  });
});

describe('TwinView', () => {
  it('받기 전에는 숫자 대신 —', () => {
    const html = render(null);

    expect(html).toContain('기다리는 중');
    expect(html).not.toContain('0 ms</b>');
    expect(html.match(/<b>—<\/b>/g)).toHaveLength(8);
  });

  it('늦으면 넘은 값과 2° 이상인 관절을 강조한다', () => {
    const html = render(sampleOf('warn'));

    expect(html).toContain('Unity가 조금 늦어요');
    expect(html).toContain('<b class="over">140 ms</b>');
    expect(html.match(/class="watch"/g)).toHaveLength(1);
  });

  it('메시지가 끊기면 마지막 값을 지금 값처럼 보여 주지 않는다', () => {
    const html = render(sampleOf('ok'), 5000);

    expect(html).toContain('is-stale');
    expect(html).not.toContain('60 ms');
    expect(html).not.toContain('1.1°');
  });
});
