import type { IconName } from '../../../shared/ui/Icon';
import type { Tone } from '../../../shared/ui/tone';
import type { Scenario, ScenarioGroup } from './scenarios';

export type Verdict = 'pass' | 'fail' | 'run' | 'todo';

export const VERDICTS: Readonly<Record<Verdict, { readonly tone: Tone; readonly icon: IconName; readonly label: string }>> = {
  pass: { tone: 'go', icon: 'check', label: '합격' },
  fail: { tone: 'fault', icon: 'cross', label: '불합격' },
  run: { tone: 'manual', icon: 'go', label: '진행 중' },
  todo: { tone: 'hold', icon: 'ring', label: '대기' },
};

export const VERDICT_ORDER: readonly Verdict[] = ['pass', 'fail', 'run', 'todo'];

/**
 * evaluate.py 판정 규칙
 * - S, M: 모든 회차가 합격해야 통과, 한 번이라도 불합격이면 즉시 불합격
 * - F(고장 주입): 회차를 다 채운 뒤 정답이 FAULT_PASS_COUNT 이상이면 합격
 */
export class ScenarioEvaluator {
  static readonly FAULT_PASS_COUNT = 3;

  verdict(s: Scenario): Verdict {
    const runs = s.runs;
    if (!runs.length) return 'todo';
    if (!s.fault && runs.includes('f')) return 'fail';
    if (runs.includes('r') || runs.length < s.repeats) return 'run';
    if (s.fault) return runs.filter((r) => r === 'p').length >= ScenarioEvaluator.FAULT_PASS_COUNT ? 'pass' : 'fail';
    return 'pass';
  }

  summarize(groups: readonly ScenarioGroup[]): Record<Verdict, number> {
    const counts: Record<Verdict, number> = { pass: 0, fail: 0, run: 0, todo: 0 };
    groups.forEach((g) => g.scenarios.forEach((s) => { counts[this.verdict(s)] += 1; }));
    return counts;
  }
}
