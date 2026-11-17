import { Sheet } from '../../../shared/ui';

const METRICS: ReadonlyArray<{ readonly label: string; readonly value: string; readonly goal: string }> = [
  { label: '1순위 정답률', value: '73%', goal: '목표 70% 이상' },
  { label: '넘김 비율', value: '23%', goal: '목표 30% 이하' },
  { label: '평균 응답', value: '41 s', goal: '목표 60 s 이하' },
];

export function FaultEvalSheet() {
  return (
    <Sheet title="고장 주입 평가" meta="eval_faults.py · 목표(초안)">
      <div className="metrics3">
        {METRICS.map((m) => (
          <div key={m.label}><span>{m.label}</span><b>{m.value}</b><span>{m.goal}</span></div>
        ))}
      </div>
    </Sheet>
  );
}
