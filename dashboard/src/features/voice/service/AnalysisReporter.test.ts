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

  it('요약을 청하면 평가와 첫 확인 항목만 전한다', async () => {
    const { text } = await setup([run()]).reporter.report(true);
    expect(text).toBe('요약하면, FR5 꼬치에서 삽입 중 막대에 걸려 멈췄습니다. 먼저 이것부터 확인해 보세요. 손-눈 보정을 확인하세요.');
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

  it('성공한 실행은 건너뛰고 가장 최근에 멈춘 실행을 전한다', async () => {
    const ok = run({ name: '20261203_233928_coc_kitting', task: 'kitting', outcome: 'done' });
    const bad = run({ name: '20261203_232937_coc_kitting', task: 'kitting', outcome: 'fail', analyzed_at: null, state: 'pending', analysis: null });
    let current: StoredRunDetail = bad;
    const asked: string[] = [];
    const timers = new FakeTimers();
    const said: string[] = [];
    const reporter = new AnalysisReporter(
      { listRuns: async () => [ok, bad], getRun: async (name) => (asked.push(name), current), analyzeRun: async (name) => void asked.push(name) },
      timers, { pollSeconds: 5, timeoutSeconds: 10 }, (text) => said.push(text));
    await reporter.report();
    current = run({ name: bad.name, task: 'kitting', outcome: 'fail' });
    timers.pending.shift()?.task();
    await new Promise((resolve) => setTimeout(resolve));
    expect(asked).toEqual([bad.name, bad.name]);
    expect(said[0]).toContain('가장 최근에 멈춘 건 12월 3일 23시 29분 FR5 키팅 실행이에요. 그 뒤에 한 실행은 멈추지 않았어요.');
  });

  it('기록이 없으면 없다고 한다', async () => {
    expect((await setup([]).reporter.report()).answered).toBe(false);
  });
});
