import { describe, expect, it } from 'vitest';
import { FakeTimers } from '../../../shared/rosbridge/testDoubles';
import type { StoredRunDetail } from '../../llm';
import { AnalysisReporter, type RunSource } from './AnalysisReporter';

const run = (patch: Partial<StoredRunDetail> = {}): StoredRunDetail => ({
  name: 'r1', robot: 'fr5', task: 'skewer', escalated: false, has_fix: false, analyzed_at: '2026-11-30', state: 'done',
  summary: {}, fix_md: null,
  analysis: {
    overall_assessment: '삽입 중 막대에 걸려 멈췄습니다',
    findings: [{ anomaly: 'a', likely_causes: [{ cause_code: 'ALIGN', explanation: '정렬 오차가 컸습니다.', confidence: 0.8 }] }],
    recommended_checks: ['손-눈 보정을 확인하세요', '막대 위치를 다시 재세요', '세 번째 항목'],
  },
  ...patch,
});
const unanalyzed = run({ analyzed_at: null, state: 'prompt_ready', analysis: null });

function setup(items: StoredRunDetail[], detail: () => StoredRunDetail = () => items[0]) {
  const started: string[] = [];
  const said: string[] = [];
  const timers = new FakeTimers();
  const runs: RunSource = {
    listRuns: async () => items,
    getRun: async () => detail(),
    analyzeRun: async (name) => void started.push(name),
  };
  const reporter = new AnalysisReporter(runs, timers, { pollSeconds: 5, timeoutSeconds: 10 }, (text) => said.push(text));
  const tick = async () => {
    timers.pending.shift()?.task();
    await new Promise((resolve) => setTimeout(resolve));
  };
  return { reporter, started, said, timers, tick };
}

describe('AnalysisReporter', () => {
  it('분석된 실행은 평가·원인·확인 항목을 전한다', async () => {
    const { reporter, started } = setup([run()]);
    const { text } = await reporter.report();
    expect(text).toContain('삽입 중 막대에 걸려 멈췄습니다. 가장 유력한 원인은 이거예요. 정렬 오차가 컸습니다.');
    expect(text).toContain('손-눈 보정을 확인하세요. 막대 위치를 다시 재세요.');
    expect(text).not.toContain('세 번째');
    expect(started).toEqual([]);
  });

  it('분석 전이면 시작하고, 끝나면 알린다', async () => {
    let current = unanalyzed;
    const { reporter, started, said, tick } = setup([unanalyzed], () => current);
    expect((await reporter.report()).text).toContain('분석을 시작했어요');
    expect((await reporter.report()).text).toContain('분석하고 있어요');
    expect(started).toEqual(['r1']);
    await tick();
    expect(said).toEqual([]);
    current = run();
    await tick();
    expect(said[0]).toContain('분석 결과예요');
  });

  it('실패하거나 오래 걸리면 알리고 그만 기다린다', async () => {
    const failed = setup([unanalyzed], () => ({ ...unanalyzed, state: 'failed', state_reason: '로그 없음' }));
    await failed.reporter.report();
    await failed.tick();
    expect(failed.said[0]).toContain('로그 없음');

    const slow = setup([unanalyzed]);
    await slow.reporter.report();
    await slow.tick();
    await slow.tick();
    expect(slow.said[0]).toContain('오래 걸리고');
    expect(slow.timers.pending).toEqual([]);
  });

  it('기록이 없으면 없다고 한다', async () => {
    expect((await setup([]).reporter.report()).answered).toBe(false);
  });
});
