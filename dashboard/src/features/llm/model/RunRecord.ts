import type { FailedRun, RunStatus } from './types';

export interface RunView {
  readonly dir: string;
  readonly title: string;
  readonly failure: string;
  readonly status: RunStatus;
  readonly summaryJson: string;
  readonly stored: boolean;
  /** 저장된 실행의 분석 상태 (results/status.json): prompt_ready | pending | analyzing | done | failed | stale */
  readonly state?: string;
  readonly source?: string | null;
  readonly needsReview?: boolean;
}

/** 불합격 실행 하나와 그 분석 진행 상태(넘김 여부, Claude 세션) */
export class RunRecord {
  status: RunStatus;
  session: string | null = null;

  constructor(readonly data: FailedRun) {
    const stored = data.stored;
    if (stored) this.status = stored.escalated || stored.source === 'claude_code' ? 'esc' : 'done';
    else this.status = data.fresh ? 'todo' : 'esc';
  }

  /** AI 서버에 저장된 실제 분석 결과인가 (아니면 시연용) */
  get isStored(): boolean {
    return this.data.stored !== undefined;
  }

  /** 화면·LLM 에 보여 줄 요약: 저장된 실행은 analysis.json 의 summary */
  get summary(): unknown {
    return this.data.stored?.summary ?? this.data.summary;
  }

  get runDir(): string {
    return `runs/${this.data.dir}`;
  }

  get title(): string {
    return `${this.data.scenario} · ${this.data.repeat}`;
  }

  get summaryText(): string {
    return JSON.stringify(this.summary);
  }

  toView(): RunView {
    return {
      dir: this.runDir,
      title: this.title,
      failure: this.data.failure,
      status: this.status,
      summaryJson: JSON.stringify(this.summary, null, 2),
      stored: this.isStored,
      state: this.data.stored?.state,
      source: this.data.stored?.source,
      needsReview: this.data.stored?.needs_review,
    };
  }
}
