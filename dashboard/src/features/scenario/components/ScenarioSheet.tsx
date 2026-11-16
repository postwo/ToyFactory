import { Fragment, useMemo } from 'react';
import { Sheet, StatusBadge, toneClass } from '../../../shared/ui';
import { ScenarioEvaluator, VERDICT_ORDER, VERDICTS } from '../model/ScenarioEvaluator';
import { SCENARIO_GROUPS, type Scenario } from '../model/scenarios';

const MAX_DOTS = 20;
const evaluator = new ScenarioEvaluator();

function RunDots({ scenario }: { readonly scenario: Scenario }) {
  const count = Math.min(scenario.repeats, MAX_DOTS);
  return (
    <span className="runs">
      {Array.from({ length: count }, (_, i) => <i key={i} className={scenario.runs[i]} />)}
    </span>
  );
}

function ScenarioRow({ scenario }: { readonly scenario: Scenario }) {
  const verdict = VERDICTS[evaluator.verdict(scenario)];
  return (
    <tr>
      <td className="mono strong">{scenario.id}</td>
      <td>{scenario.title}</td>
      <td>{scenario.mode}</td>
      <td className="muted">{scenario.category}</td>
      <td><RunDots scenario={scenario} /></td>
      <td className="mono muted nowrap">{scenario.limit}</td>
      <td><StatusBadge tone={verdict.tone} icon={verdict.icon}>{verdict.label}</StatusBadge></td>
    </tr>
  );
}

export function ScenarioSheet() {
  const counts = useMemo(() => evaluator.summarize(SCENARIO_GROUPS), []);
  return (
    <Sheet title="시나리오 판정" meta="run_scenario.py · evaluate.py" aside={<span className="k">S는 모든 회차 합격해야 통과</span>}>
      <div className="sum">
        {VERDICT_ORDER.map((v) => (
          <div key={v} className={toneClass(VERDICTS[v].tone)}>
            <span className="k">{VERDICTS[v].label}</span>
            <b>{counts[v]}</b>
          </div>
        ))}
      </div>
      <div className="scroll">
        <table>
          <thead><tr><th>ID</th><th>시나리오</th><th>모드</th><th>분류</th><th>회차</th><th>제한</th><th>판정</th></tr></thead>
          <tbody>
            {SCENARIO_GROUPS.map((group) => (
              <Fragment key={group.title}>
                <tr className="grp"><td colSpan={7}>{group.title}</td></tr>
                {group.scenarios.map((s) => <ScenarioRow key={s.id} scenario={s} />)}
              </Fragment>
            ))}
          </tbody>
        </table>
      </div>
    </Sheet>
  );
}
