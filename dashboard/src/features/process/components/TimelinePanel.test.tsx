import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { layoutTimeline, type TimelineRecord } from '../domain/timeline';
import { TimelineView } from './TimelinePanel';

const record: TimelineRecord = {
  origin: 0, partial: false, marks: [],
  segments: [{ round: 1, step: 3, start: 0, end: 125_400 }, { round: 1, step: 4, start: 125_400, end: null }],
};

describe('TimelineView', () => {
  it('칸마다 그 구간에 걸린 초를 적고, 진행 중인 칸은 지금까지의 초', () => {
    const html = renderToStaticMarkup(<TimelineView layout={layoutTimeline(record, 137_400)} partial={false} />);

    expect(html).toContain('<span>125초</span>');
    expect(html).toContain('<span>12초</span>');
    expect(html).toContain('R1 3. 키팅 2:05');
  });

  it('기록이 없어도 0~16분 눈금과 FR5 · LIMO 줄을 그린다', () => {
    const html = renderToStaticMarkup(<TimelineView layout={null} partial={false} />);

    expect(html).toContain('아직 기록 없음');
    expect(html).toContain('>0분<');
    expect(html).toContain('>16분<');
    expect(html).toContain('>FR5<');
    expect(html).toContain('>LIMO<');
  });
});
