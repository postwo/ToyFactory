import { SheetHeader, StatusBadge, type Tone } from '../../../shared/ui';
import type { RunView } from '../model/RunRecord';
import type { RunStatus } from '../model/types';
import { useLlm, useLlmState } from './LlmContext';

const RUN_STATUS: Readonly<Record<RunStatus, { readonly tone: Tone; readonly label: string }>> = {
  done: { tone: 'go', label: 'Ollama 완료' },
  esc: { tone: 'manual', label: 'Claude Code 진단' },
  todo: { tone: 'hold', label: '분석 전' },
};

/** 저장된 실행의 분석 상태 (results/status.json). 분석이 끝났으면 누가 분석했는지로 나눈다. */
function storedStatus(run: RunView): { readonly tone: Tone; readonly label: string } {
  switch (run.state) {
    case 'prompt_ready': return { tone: 'hold', label: '분석 전' };
    case 'pending': return { tone: 'hold', label: '분석 대기' };
    case 'analyzing': return { tone: 'wait', label: '분석 중' };
    case 'failed': return { tone: 'fault', label: '분석 실패' };
    case 'stale': return { tone: 'wait', label: '다시 분석 필요' };
    default:
      return run.source === 'claude_code' ? { tone: 'manual', label: 'Claude Code 진단' }
        : run.source === 'rules' ? { tone: 'wait', label: '규칙 기반 대체' } : { tone: 'go', label: 'Ollama 완료' };
  }
}

/** 불합격 실행 목록 + 선택한 실행의 summary.json */
export function RunPanel() {
  const llm = useLlm();
  const { runs, current, settings } = useLlmState();
  return (
    <section className="sheet flush runsheet">
      <SheetHeader className="run-head" title={settings.demo ? '불합격 실행 (시연)' : '분석한 실행'} meta={settings.demo ? 'runs/' : 'AI 서버 · runs/*/results'} />
      <div className="run-list">
        {!runs.length && <div className="msg-sys">실행이 없습니다. 위 연결 줄의 안내를 확인하세요.</div>}
        {runs.map((run, i) => {
          const status = run.stored ? storedStatus(run) : RUN_STATUS[run.status];
          return (
            <button key={run.dir} className="runbtn" type="button" aria-current={i === current} onClick={() => llm.select(i)}>
              <b>{run.title}</b>
              <span className="run-badges">
                <StatusBadge tone={status.tone} small>{status.label}</StatusBadge>
                {run.needsReview && <StatusBadge tone="alert" small>확인 필요</StatusBadge>}
              </span>
              <small>{run.failure}</small>
              <small className="mono">{run.dir}/</small>
            </button>
          );
        })}
      </div>
      <div className="json-box">
        <span className="k">{runs[current]?.stored ? 'summary · analysis.json 의 로그 요약 (두 LLM 공통 입력)' : 'summary.json · 두 LLM 공통 입력'}</span>
        <pre className="json">{runs[current]?.summaryJson}</pre>
      </div>
    </section>
  );
}
