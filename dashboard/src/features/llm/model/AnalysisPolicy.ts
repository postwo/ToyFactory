import { CAUSE_CODES, type AnalysisResult, type RunSummary, type Validation } from './types';

/**
 * Ollama 1차 결과를 검증하고 Claude Code 로 넘길지 결정합니다.
 * 넘김 조건: 연결·형식 오류 · 근거 부족 · UNKNOWN · 확신도 미달 · 같은 원인 연속 실패
 */
export class AnalysisPolicy {
  static readonly STREAK_LIMIT = 2;

  constructor(private readonly minConfidence: number) {}

  validate(result: AnalysisResult, summary: RunSummary): Validation {
    const top = result.root_causes?.[0];
    if (!top) return { ok: false, why: '형식 오류' };
    if (!(CAUSE_CODES as readonly string[]).includes(top.code)) return { ok: false, why: '목록에 없는 원인 코드' };
    const known = summary.events.map((e) => e.id);
    const evidence = top.evidence ?? [];
    const missing = evidence.filter((id) => !known.includes(id));
    if (missing.length || !evidence.length) return { ok: false, why: `근거 부족 (이벤트 #${missing.join(', #')} 없음)` };
    return { ok: true };
  }

  escalationReason(result: AnalysisResult | null, validation: Validation, streak: number, error: string | null): string | null {
    if (error) return `Ollama ${error}`;
    if (!validation.ok) return validation.why ?? '형식 오류';
    const top = result?.root_causes[0];
    if (!top) return '형식 오류';
    if (top.code === 'UNKNOWN') return '1순위 원인 UNKNOWN';
    if (top.confidence < this.minConfidence) return `확신도 ${top.confidence.toFixed(2)} < ${this.minConfidence}`;
    if (streak >= AnalysisPolicy.STREAK_LIMIT) return `같은 원인으로 ${AnalysisPolicy.STREAK_LIMIT}회 연속 실패`;
    return null;
  }

  /** 화면에 보여 줄 넘김 규칙 */
  rules(): string[] {
    return ['넘김: UNKNOWN·근거 부족', `확신도 < ${this.minConfidence}`, '연결·형식 오류', `같은 원인 ${AnalysisPolicy.STREAK_LIMIT}회 연속`];
  }
}
