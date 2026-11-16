import type { FailedRun, RunStatus } from './types';

export interface RunView {
  readonly dir: string;
  readonly title: string;
  readonly failure: string;
  readonly status: RunStatus;
  readonly summaryJson: string;
}

/** 불합격 실행 하나와 그 분석 진행 상태(넘김 여부, Claude 세션) */
export class RunRecord {
  status: RunStatus;
  session: string | null = null;

  constructor(readonly data: FailedRun) {
    this.status = data.fresh ? 'todo' : 'esc';
  }

  get runDir(): string {
    return `runs/${this.data.dir}`;
  }

  get title(): string {
    return `${this.data.scenario} · ${this.data.repeat}`;
  }

  get summaryText(): string {
    return JSON.stringify(this.data.summary);
  }

  toView(): RunView {
    return {
      dir: this.runDir,
      title: this.title,
      failure: this.data.failure,
      status: this.status,
      summaryJson: JSON.stringify(this.data.summary, null, 2),
    };
  }
}
