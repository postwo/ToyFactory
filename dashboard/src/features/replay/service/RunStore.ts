import type { RecordedMessage, RunMeta } from '../domain/recording';

/** 녹화를 보관하는 곳 */
export interface RunStore {
  saveRun(run: RunMeta): Promise<void>;
  /** seq 는 한 실행 안에서 0 부터 늘어나는 조각 번호 */
  appendChunk(runId: string, seq: number, messages: readonly RecordedMessage[]): Promise<void>;
  /** 최신 순 */
  listRuns(): Promise<RunMeta[]>;
  /** 저장한 순서대로 */
  loadMessages(runId: string): Promise<RecordedMessage[]>;
}

export const newestFirst = (runs: RunMeta[]): RunMeta[] => runs.sort((a, b) => b.startedAt - a.startedAt);

/** 새로고침하면 사라지는 보관소. 데모와 시험, 브라우저 저장소를 못 쓰는 경우에 씁니다. */
export class MemoryRunStore implements RunStore {
  private readonly runs = new Map<string, RunMeta>();
  private readonly chunks = new Map<string, Map<number, readonly RecordedMessage[]>>();

  async saveRun(run: RunMeta): Promise<void> {
    this.runs.set(run.id, run);
  }

  async appendChunk(runId: string, seq: number, messages: readonly RecordedMessage[]): Promise<void> {
    const chunks = this.chunks.get(runId) ?? new Map<number, readonly RecordedMessage[]>();
    chunks.set(seq, messages);
    this.chunks.set(runId, chunks);
  }

  async listRuns(): Promise<RunMeta[]> {
    return newestFirst([...this.runs.values()]);
  }

  async loadMessages(runId: string): Promise<RecordedMessage[]> {
    const chunks = [...(this.chunks.get(runId) ?? [])].sort(([a], [b]) => a - b);
    return chunks.flatMap(([, messages]) => messages);
  }
}
