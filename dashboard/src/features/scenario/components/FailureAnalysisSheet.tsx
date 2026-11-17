import { cx } from '../../../shared/lib/classNames';
import { Sheet, StatusBadge, toneClass, type Tone } from '../../../shared/ui';

const PIPELINE: ReadonlyArray<{ readonly title: string; readonly detail: string; readonly tone: Tone }> = [
  { title: 'rosbag 요약', detail: 'summary.json', tone: 'go' },
  { title: 'Ollama 1차', detail: '넘김 조건 걸림', tone: 'wait' },
  { title: 'Claude Code 2차', detail: '읽기 전용 진단', tone: 'manual' },
];

const DIAGNOSES: ReadonlyArray<{ readonly source: string; readonly code: string; readonly text: string }> = [
  {
    source: 'Ollama 1순위 원인 · 확신도 0.48 < 0.6',
    code: 'UNKNOWN',
    text: '20.0–24.5 s 구간 라인 검출 실패율이 0.62로 올랐지만, 제자리 회전이 길어진 이유는 요약만으로 확정하기 어렵습니다.',
  },
  {
    source: 'Claude Code 진단 · claude_analysis.md',
    code: 'LINE_THRESHOLD',
    text: '직전 성공 실행과 비교해 라인 색 Hue 하한이 바뀌었고, 탐색 회전 중 라인을 늦게 다시 잡았습니다. config.yaml 비교와 frames/ 3장이 근거입니다.',
  },
];

export function FailureAnalysisSheet({ onOpenLlm }: { readonly onOpenLlm: () => void }) {
  return (
    <Sheet title="실패 원인 분석" meta="make analyze → escalate" tone="fault">
      <code className="k plain">runs/2026-10-26_101400_s6/</code>
      <div>
        <StatusBadge tone="fault" icon="cross">S6 2회차 불합격</StatusBadge>
        <div className="fail-detail">LINE_LOST 기록 3.6 s (기준 3.0 ± 0.3 s)</div>
      </div>
      <div className="pipe">
        {PIPELINE.map((step) => (
          <div key={step.title} className={cx('on', toneClass(step.tone))}>
            <b>{step.title}</b>{step.detail}
          </div>
        ))}
      </div>
      {DIAGNOSES.map((d) => (
        <div key={d.code} className="cause-box">
          <span className="k">{d.source}</span>
          <code>{d.code}</code>
          <p>{d.text}</p>
        </div>
      ))}
      <button className="btn self-start" type="button" onClick={onOpenLlm}>LLM 창에서 열기</button>
      <div className="note">분석은 판정을 바꾸지 않고 코드를 고치지 않습니다. 수정은 사람이 요청하고 계획을 승인한 뒤에만 합니다.</div>
    </Sheet>
  );
}
