/** "분석 결과 알려줘": 가장 최근 실행의 분석을 전하고, 아직 분석 전이면 분석을 시작해 끝나면 전합니다. */
import type { Timers } from '../../../shared/rosbridge';
import { HttpClient } from '../../llm/api/HttpClient';
import type { StoredRunDetail, StoredRunItem } from '../../llm';
import { describeAnalysis } from '../domain/analysisReport';
import type { Answer } from '../domain/types';

/** AI 서버(server/ai_server)의 저장된 실행. 대시보드의 AiServerClient 가 구현합니다. */
export interface RunSource {
  listRuns(): Promise<readonly StoredRunItem[]>;
  getRun(name: string): Promise<StoredRunDetail>;
  analyzeRun(name: string, claude: boolean): Promise<unknown>;
}

export interface AnalysisTiming {
  readonly pollSeconds: number;
  readonly timeoutSeconds: number;
}

const done = (run: StoredRunItem) => run.analyzed_at !== null && (run.state ?? 'done') === 'done';

export class AnalysisReporter {
  private waitingFor: string | null = null;

  constructor(
    private readonly runs: RunSource,
    private readonly timers: Timers,
    private readonly timing: AnalysisTiming,
    /** 나중에 끝난 분석을 알릴 때 */
    private readonly announce: (text: string) => void,
  ) {}

  async report(): Promise<Answer> {
    const [latest] = await this.runs.listRuns();
    if (!latest) return { answered: false, text: '아직 분석할 실행 기록이 없어요.' };
    if (done(latest)) return { answered: true, text: describeAnalysis(await this.runs.getRun(latest.name)) };
    if (this.waitingFor) return { answered: false, text: '지금 분석하고 있어요. 끝나면 바로 알려 드릴게요.' };
    if (latest.state !== 'analyzing') await this.runs.analyzeRun(latest.name, false);
    this.waitingFor = latest.name;
    this.poll(latest.name, Math.ceil(this.timing.timeoutSeconds / this.timing.pollSeconds));
    return { answered: true, text: '아직 분석 전이라 지금 분석을 시작했어요. 끝나면 알려 드릴게요.' };
  }

  private poll(name: string, left: number): void {
    this.timers.after(this.timing.pollSeconds * 1000, async () => {
      try {
        const run = await this.runs.getRun(name);
        if (done(run)) return this.finish(describeAnalysis(run));
        if (run.state === 'failed') return this.finish(`분석에 실패했어요. ${run.state_reason ?? ''}`.trim());
        if (left <= 1) return this.finish('분석이 오래 걸리고 있어요. 잠시 뒤에 다시 물어봐 주세요.');
        this.poll(name, left - 1);
      } catch (error) {
        this.finish(`분석 상태를 확인하지 못했어요. (${HttpClient.describe(error)})`);
      }
    });
  }

  private finish(text: string): void {
    this.waitingFor = null;
    this.announce(text);
  }
}
