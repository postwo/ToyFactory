import type { Tone } from '../../../shared/ui/tone';

export const CAUSE_CODES = [
  'LINE_THRESHOLD', 'LOW_LIGHT', 'CPU_OVERLOAD', 'SPEED_TOO_HIGH', 'STOP_POSE_OFFSET', 'NO_OBJECT', 'UNKNOWN',
] as const;
export type CauseCode = (typeof CAUSE_CODES)[number];

export interface RootCause {
  readonly rank: number;
  readonly code: string;
  readonly confidence: number;
  readonly description: string;
  readonly evidence: readonly number[];
}

/** Ollama 가 JSON 스키마로 돌려주는 1차 분석 */
export interface AnalysisResult {
  readonly phenomenon: string;
  readonly root_causes: readonly RootCause[];
  readonly how_to_verify: string;
  readonly actions: readonly string[];
}

/** Claude Code 브리지 응답 */
export interface ClaudeReply {
  readonly session?: string;
  readonly md: string;
  readonly plan?: boolean;
  readonly code?: string;
}

export interface SummaryEvent {
  readonly id: number;
  readonly t: number;
  readonly from: string;
  readonly to: string;
  readonly cause: string;
}

/** rosbag 요약: 두 LLM 의 공통 입력 */
export interface RunSummary {
  readonly scenario: number;
  readonly fault?: string;
  readonly failures: readonly string[];
  readonly events: readonly SummaryEvent[];
  readonly metrics: Readonly<Record<string, Readonly<Record<string, number>>>>;
  readonly anomalies?: ReadonlyArray<Readonly<Record<string, string | number>>>;
  readonly vs_last_pass: Readonly<Record<string, unknown>>;
  readonly root_cause_options: readonly string[];
}

/** 시연 모드에서 재생할 저장된 응답 */
export interface DemoScript {
  readonly ms: number;
  readonly out: AnalysisResult;
  readonly chat?: string;
  readonly claude?: ClaudeReply & { readonly ms: number };
}

/* ───── AI 서버에 저장된 분석 결과 (GET /runs, analysis/analyze.py 가 만든 analysis.json) ───── */

export type StoredSource = 'ollama' | 'claude_code' | 'rules';

export interface StoredCause {
  readonly cause_code: string;
  readonly explanation?: string;
  readonly confidence?: number | null;
}

export interface StoredFinding {
  readonly anomaly?: string;
  readonly likely_causes?: readonly StoredCause[];
  readonly evidence_sufficient?: boolean;
}

export interface StoredAttempt {
  readonly stage: string;
  readonly ok: boolean;
  readonly skipped?: boolean;
  readonly error?: string | null;
  readonly latency_ms?: number | null;
}

export interface StoredAnalysis {
  readonly status?: string;
  readonly overall_assessment?: string;
  readonly findings?: readonly StoredFinding[];
  readonly recommended_checks?: readonly string[];
  readonly source?: StoredSource | null;
  readonly escalated?: boolean;
  readonly escalation_reasons?: readonly string[];
  readonly attempts?: readonly StoredAttempt[];
}

export interface StoredRunItem {
  readonly name: string;
  readonly robot: 'fr5' | 'limo';
  readonly task?: string | null;
  readonly scenario?: string | number | null;
  /** FR5: done / aborted */
  readonly outcome?: string | null;
  readonly items_placed?: number | null;
  readonly items_planned?: number | null;
  readonly stopped_by?: string | null;
  readonly source?: StoredSource | null;
  readonly escalated: boolean;
  readonly top_cause?: { readonly cause_code: string; readonly confidence: number } | null;
  readonly has_fix: boolean;
  /** 분석 전이면 null */
  readonly analyzed_at: string | null;
  /** results/status.json (analysis/auto_analyze.py): prompt_ready | pending | analyzing | done | failed | stale */
  readonly state?: string;
  readonly state_reason?: string | null;
  readonly needs_review?: boolean;
  readonly review_reason?: string | null;
  readonly has_prompt?: boolean;
  readonly evidence_count?: number;
  readonly updated_at?: string | null;
}

/** 대화 한 줄 (runs/<실행>/results/chat.jsonl). 새로고침해도 대화가 남게 AI 서버에 저장한다 */
export interface StoredChatTurn {
  readonly who: 'user' | 'ollama' | 'claude';
  readonly to?: Backend;
  readonly text: string;
  readonly at?: string;
  readonly model?: string;
  readonly ms?: number;
  readonly session?: string;
}

export interface StoredRunDetail extends StoredRunItem {
  readonly summary: Readonly<Record<string, unknown>>;
  /** 분석 전(프롬프트만 있거나 분석 대기)이면 null */
  readonly analysis: StoredAnalysis | null;
  /** LLM 에 보내는(보낸) 프롬프트 원문 (prompts/cause_prompt.txt) */
  readonly prompt?: string | null;
  /** results/status.json 원문 */
  readonly status?: Readonly<Record<string, unknown>>;
  /** 증거 사진: 파일 이름과 설명. 사진은 AiServerClient.evidenceImageUrl 로 받는다 */
  readonly evidence?: readonly { readonly file: string; readonly caption: string }[];
  /** analysis/fix.py 의 코드 수정 기록 (results/fix.md) */
  readonly fix_md: string | null;
  /** 저장된 대화 (오래된 것부터) */
  readonly chat?: readonly StoredChatTurn[];
}

export interface FailedRun {
  readonly dir: string;
  readonly scenario: string;
  readonly repeat: string;
  readonly failure: string;
  /** 같은 원인으로 연속 실패한 횟수 */
  readonly streak: number;
  readonly fresh?: boolean;
  readonly summary: RunSummary;
  /** 시연용 저장 응답. 저장된 분석 결과(stored)에는 없습니다. */
  readonly demo?: DemoScript;
  /** AI 서버에서 읽은 실제 분석 결과 */
  readonly stored?: StoredRunDetail;
}

export type RunStatus = 'done' | 'esc' | 'todo';
export type Backend = 'ollama' | 'claude';
export type Route = 'auto' | Backend;
export type Decision = 'pending' | 'approved' | 'rejected';

export interface Validation {
  readonly ok: boolean;
  readonly why?: string;
}

/** 대화 한 줄. at: 화면에 생긴 시각(ISO). 질문·답변 카드에 보인다 */
export type ThreadMessage = ThreadMessageBody & { readonly at?: string };

type ThreadMessageBody =
  | { readonly kind: 'system'; readonly id: number; readonly text: string }
  | { readonly kind: 'user'; readonly id: number; readonly to: Backend; readonly text: string }
  | { readonly kind: 'typing'; readonly id: number; readonly who: string }
  | { readonly kind: 'analysis'; readonly id: number; readonly result: AnalysisResult; readonly validation: Validation; readonly ms: number; readonly model: string }
  | { readonly kind: 'ollama'; readonly id: number; readonly markdown: string; readonly ms: number; readonly model: string }
  | { readonly kind: 'claude'; readonly id: number; readonly reply: ClaudeReply; readonly ms: number; readonly decision?: Decision }
  | { readonly kind: 'stored'; readonly id: number; readonly detail: StoredRunDetail }
  | { readonly kind: 'fix'; readonly id: number; readonly markdown: string }
  | { readonly kind: 'notice'; readonly id: number; readonly tone: Tone; readonly title: string; readonly text: string };

type DistributiveOmit<T, K extends PropertyKey> = T extends unknown ? Omit<T, K> : never;
export type NewThreadMessage = DistributiveOmit<ThreadMessage, 'id'>;
