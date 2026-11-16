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

export interface FailedRun {
  readonly dir: string;
  readonly scenario: string;
  readonly repeat: string;
  readonly failure: string;
  /** 같은 원인으로 연속 실패한 횟수 */
  readonly streak: number;
  readonly fresh?: boolean;
  readonly summary: RunSummary;
  readonly demo: DemoScript;
}

export type RunStatus = 'done' | 'esc' | 'todo';
export type Backend = 'ollama' | 'claude';
export type Route = 'auto' | Backend;
export type Decision = 'pending' | 'approved' | 'rejected';

export interface Validation {
  readonly ok: boolean;
  readonly why?: string;
}

export type ThreadMessage =
  | { readonly kind: 'system'; readonly id: number; readonly text: string }
  | { readonly kind: 'user'; readonly id: number; readonly to: Backend; readonly text: string }
  | { readonly kind: 'typing'; readonly id: number; readonly who: string }
  | { readonly kind: 'analysis'; readonly id: number; readonly result: AnalysisResult; readonly validation: Validation; readonly ms: number; readonly model: string }
  | { readonly kind: 'ollama'; readonly id: number; readonly markdown: string; readonly ms: number; readonly model: string }
  | { readonly kind: 'claude'; readonly id: number; readonly reply: ClaudeReply; readonly ms: number; readonly decision?: Decision }
  | { readonly kind: 'notice'; readonly id: number; readonly tone: Tone; readonly title: string; readonly text: string };

type DistributiveOmit<T, K extends PropertyKey> = T extends unknown ? Omit<T, K> : never;
export type NewThreadMessage = DistributiveOmit<ThreadMessage, 'id'>;
