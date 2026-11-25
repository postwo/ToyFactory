import type { FailedRun, RunSummary, StoredAnalysis, StoredCause, StoredRunDetail, StoredRunItem, StoredSource } from './types';

/** 저장된 실행은 LIMO 시연용 요약 형식을 쓰지 않습니다. 화면에는 stored.summary 를 그대로 보여 줍니다. */
const NO_LIMO_SUMMARY: RunSummary = { scenario: 0, failures: [], events: [], metrics: {}, vs_last_pass: {}, root_cause_options: [] };

export const SOURCE_LABEL: Readonly<Record<StoredSource, string>> = {
  ollama: 'Ollama',
  claude_code: 'Claude Code',
  rules: '규칙 기반 대체',
};

const OUTCOME_LABEL: Readonly<Record<string, string>> = { done: '완료', aborted: '중단' };
const TASK_LABEL: Readonly<Record<string, string>> = { kitting: '키팅', packing: '패킹', skewer: '꼬치' };

export function sourceLabel(source: StoredSource | null | undefined): string {
  return source ? SOURCE_LABEL[source] ?? source : '분석 실패';
}

export function runTitle(item: StoredRunItem): string {
  const robot = item.robot === 'fr5' ? `FR5 ${TASK_LABEL[item.task ?? ''] ?? item.task ?? ''}`.trim() : 'LIMO';
  return item.scenario ? `${robot} · ${item.scenario}` : robot;
}

/** 목록에 보일 한 줄: 결과 · 넣은 개수 · 멈춘 원인 · 1순위 원인 */
export function runLine(item: StoredRunItem): string {
  const parts: string[] = [];
  if (item.outcome) parts.push(OUTCOME_LABEL[item.outcome] ?? item.outcome);
  if (item.items_planned) parts.push(`${item.items_placed ?? 0}/${item.items_planned}개`);
  if (item.stopped_by) parts.push(`멈춤 ${item.stopped_by}`);
  const top = item.top_cause;
  if (top && top.cause_code !== 'NONE') parts.push(`원인 ${top.cause_code} ${top.confidence.toFixed(2)}`);
  else if (top) parts.push('이상 없음');
  return parts.join(' · ') || '요약 없음';
}

export function toFailedRun(detail: StoredRunDetail): FailedRun {
  return {
    dir: detail.name,
    scenario: runTitle(detail),
    repeat: detail.name,
    failure: runLine(detail),
    streak: 0,
    summary: NO_LIMO_SUMMARY,
    stored: detail,
  };
}

export interface RankedCause extends StoredCause {
  readonly rank: number;
  readonly anomaly?: string;
}

/** 모든 발견의 원인을 확신도 순으로 펼칩니다. */
export function rankedCauses(analysis: StoredAnalysis): RankedCause[] {
  const all = (analysis.findings ?? []).flatMap((f) => (f.likely_causes ?? []).map((c) => ({ ...c, anomaly: f.anomaly })));
  return all
    .sort((a, b) => (b.confidence ?? -1) - (a.confidence ?? -1))
    .map((c, i) => ({ ...c, rank: i + 1 }));
}
