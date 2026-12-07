import type { RecordedMessage, RunMeta } from '../domain/recording';
import { newestFirst, type RunStore } from './RunStore';

const DB_NAME = 'toyfactory-replay';
const DB_VERSION = 1;
const RUNS = 'runs';
const CHUNKS = 'chunks';

interface Chunk {
  readonly runId: string;
  readonly seq: number;
  readonly messages: readonly RecordedMessage[];
}

const done = <T>(request: IDBRequest<T>): Promise<T> => new Promise((resolve, reject) => {
  request.onsuccess = () => resolve(request.result);
  request.onerror = () => reject(request.error);
});

/** 브라우저(IndexedDB)에 저장해 새로고침하거나 브라우저를 껐다 켜도 남깁니다. */
export class IndexedDbRunStore implements RunStore {
  private opening: Promise<IDBDatabase> | null = null;

  constructor(private readonly factory: IDBFactory = indexedDB) {}

  async saveRun(run: RunMeta): Promise<void> {
    await this.write(RUNS, run);
  }

  async appendChunk(runId: string, seq: number, messages: readonly RecordedMessage[]): Promise<void> {
    await this.write(CHUNKS, { runId, seq, messages } satisfies Chunk);
  }

  async listRuns(): Promise<RunMeta[]> {
    const store = (await this.database()).transaction(RUNS).objectStore(RUNS);
    return newestFirst(await done<RunMeta[]>(store.getAll()));
  }

  async loadMessages(runId: string): Promise<RecordedMessage[]> {
    const store = (await this.database()).transaction(CHUNKS).objectStore(CHUNKS);
    // 키가 [runId, seq] 라서 범위 조회 결과가 저장한 순서입니다.
    const range = IDBKeyRange.bound([runId, 0], [runId, Number.MAX_SAFE_INTEGER]);
    const chunks = await done<Chunk[]>(store.getAll(range));
    return chunks.flatMap((chunk) => chunk.messages);
  }

  private async write(name: string, value: unknown): Promise<void> {
    const transaction = (await this.database()).transaction(name, 'readwrite');
    transaction.objectStore(name).put(value);
    // 저장 공간이 모자라는 오류는 요청이 아니라 트랜잭션이 끝날 때 알 수 있습니다.
    await new Promise<void>((resolve, reject) => {
      transaction.oncomplete = () => resolve();
      transaction.onabort = () => reject(transaction.error);
    });
  }

  private database(): Promise<IDBDatabase> {
    if (this.opening) return this.opening;
    const request = this.factory.open(DB_NAME, DB_VERSION);
    request.onupgradeneeded = () => {
      request.result.createObjectStore(RUNS, { keyPath: 'id' });
      request.result.createObjectStore(CHUNKS, { keyPath: ['runId', 'seq'] });
    };
    this.opening = done(request);
    // 열기에 실패하면 다음에 다시 시도합니다.
    this.opening.catch(() => {
      this.opening = null;
    });
    return this.opening;
  }
}
