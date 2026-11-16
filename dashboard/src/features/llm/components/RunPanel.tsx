import { SheetHeader, StatusBadge, type Tone } from '../../../shared/ui';
import type { RunStatus } from '../model/types';
import { useLlm, useLlmState } from './LlmContext';

const RUN_STATUS: Readonly<Record<RunStatus, { readonly tone: Tone; readonly label: string }>> = {
  done: { tone: 'go', label: 'Ollama 완료' },
  esc: { tone: 'manual', label: 'Claude Code 진단' },
  todo: { tone: 'hold', label: '분석 전' },
};

/** 불합격 실행 목록 + 선택한 실행의 summary.json */
export function RunPanel() {
  const llm = useLlm();
  const { runs, current } = useLlmState();
  return (
    <section className="sheet flush">
      <SheetHeader className="run-head" title="불합격 실행" meta="runs/" />
      <div>
        {runs.map((run, i) => {
          const status = RUN_STATUS[run.status];
          return (
            <button key={run.dir} className="runbtn" type="button" aria-current={i === current} onClick={() => llm.select(i)}>
              <b>{run.title}</b>
              <StatusBadge tone={status.tone} small>{status.label}</StatusBadge>
              <small>{run.failure}</small>
              <small className="mono">{run.dir}/</small>
            </button>
          );
        })}
      </div>
      <div className="json-box">
        <span className="k">summary.json · 두 LLM 공통 입력</span>
        <pre className="json">{runs[current]?.summaryJson}</pre>
      </div>
    </section>
  );
}
