import { describe, expect, it } from 'vitest';
import { MarkdownParser } from '../../../shared/lib/MarkdownParser';
import { RunRecord } from './RunRecord';
import { rankedCauses, runLine, runTitle, toFailedRun } from './storedRuns';
import type { StoredRunDetail } from './types';

const DROP: StoredRunDetail = {
  name: 'fr5_sample_04', robot: 'fr5', task: 'kitting', scenario: 'S2', outcome: 'aborted',
  items_placed: 1, items_planned: 10, stopped_by: 'DROP_IN_CARRY', source: 'ollama', escalated: false,
  top_cause: { cause_code: 'GRIP_TOO_SHALLOW', confidence: 0.95 }, has_fix: true, analyzed_at: '2026-11-24T06:30:00Z',
  summary: { robot: 'fr5', outcome: { status: 'aborted' } },
  analysis: {
    source: 'ollama',
    findings: [
      { anomaly: '운반 중 놓침', likely_causes: [{ cause_code: 'CARRY_SPEED_HIGH', confidence: 0.85 }] },
      { anomaly: '얕게 잡음', likely_causes: [{ cause_code: 'GRIP_TOO_SHALLOW', confidence: 0.95 }] },
    ],
  },
  fix_md: '# 기록',
};

describe('저장된 분석 결과', () => {
  it('FR5 실행을 목록 한 줄로 요약한다', () => {
    expect(runTitle(DROP)).toBe('FR5 키팅 · S2');
    expect(runLine(DROP)).toBe('중단 · 1/10개 · 멈춤 DROP_IN_CARRY · 원인 GRIP_TOO_SHALLOW 0.95');
  });

  it('정상 실행은 이상 없음으로 보인다', () => {
    expect(runLine({ ...DROP, outcome: 'done', items_placed: 10, stopped_by: null, top_cause: { cause_code: 'NONE', confidence: 1 } }))
      .toBe('완료 · 10/10개 · 이상 없음');
  });

  it('모든 발견의 원인을 확신도 순으로 펼친다', () => {
    expect(rankedCauses(DROP.analysis!).map((c) => [c.rank, c.cause_code])).toEqual([[1, 'GRIP_TOO_SHALLOW'], [2, 'CARRY_SPEED_HIGH']]);
  });

  it('RunRecord 는 저장된 요약을 보여 주고, Claude 로 넘긴 실행은 esc 로 표시한다', () => {
    const run = new RunRecord(toFailedRun(DROP));
    expect(run.isStored).toBe(true);
    expect(run.status).toBe('done');
    expect(JSON.parse(run.summaryText)).toEqual(DROP.summary);
    expect(new RunRecord(toFailedRun({ ...DROP, escalated: true })).status).toBe('esc');
  });
});

describe('MarkdownParser 코드 블록', () => {
  it('코드 블록 안의 "- " 줄을 목록으로 바꾸지 않는다', () => {
    const blocks = new MarkdownParser().parse('## diff\n```diff\n- depth_mm: 5\n+ depth_mm: 10\n```\n- 목록');
    expect(blocks).toEqual([
      { type: 'heading', text: 'diff' },
      { type: 'code', lang: 'diff', text: '- depth_mm: 5\n+ depth_mm: 10' },
      { type: 'list', items: ['목록'] },
    ]);
  });
});
