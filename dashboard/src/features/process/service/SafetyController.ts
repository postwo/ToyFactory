import { Store } from '../../../shared/lib/Store';
import { HttpClient } from '../../llm/api/HttpClient';
import type { SafetyServer } from './MainServerClient';
import type { ProcessStore } from './ProcessStore';

/**
 * stopping 정지 보내는 중 · stopFailed 정지를 못 보냄(물리 버튼 필요)
 * resetting 해제 요청 중 · resetFailed 해제 실패 · unreachable 시작할 때 서버에 못 붙음
 */
export type SafetyStatus =
  | { readonly kind: 'idle' | 'stopping' | 'resetting' }
  | { readonly kind: 'stopFailed' | 'resetFailed' | 'unreachable'; readonly reason: string };

/** 비상 정지와 리셋. 화면 상태는 메인 서버가 확인해 준 뒤에만 바꿉니다. */
export class SafetyController {
  readonly status = new Store<SafetyStatus>({ kind: 'idle' });

  /** 요청마다 늘립니다. 늦게 도착한 이전 요청의 응답이 최신 상태를 덮지 못하게 합니다. */
  private latest = 0;

  constructor(private readonly server: SafetyServer, private readonly process: ProcessStore) {}

  /** 확인 창 없이 바로 보냅니다. 이전 요청이 끝나지 않았어도 다시 보냅니다. */
  async stop(): Promise<void> {
    const request = this.begin('stopping');
    try {
      const { estop } = await this.server.emergencyStop();
      // 정지가 걸렸다는 확인은 뒤에 다른 요청이 있었어도 알려야 합니다.
      if (estop) this.process.record('ESTOP_BUTTON');
      if (request !== this.latest) return;
      this.status.set(estop ? { kind: 'idle' } : { kind: 'stopFailed', reason: '서버가 정지를 걸지 않았습니다' });
    } catch (error) {
      if (request === this.latest) this.status.set({ kind: 'stopFailed', reason: HttpClient.describe(error) });
    }
  }

  async reset(): Promise<void> {
    const request = this.begin('resetting');
    try {
      const { estop } = await this.server.reset();
      // 해제를 기다리는 동안 비상 정지를 다시 눌렀으면 화면을 풀지 않습니다.
      if (request !== this.latest) return;
      if (estop) {
        this.status.set({ kind: 'resetFailed', reason: '서버의 비상 정지가 풀리지 않았습니다' });
        return;
      }
      this.process.reset();
      this.status.set({ kind: 'idle' });
    } catch (error) {
      if (request === this.latest) this.status.set({ kind: 'resetFailed', reason: HttpClient.describe(error) });
    }
  }

  /** 화면을 열었을 때 서버가 이미 비상 정지 중이면 그대로 보여 줍니다. */
  async sync(): Promise<void> {
    const request = this.latest;
    try {
      const { estop } = await this.server.status();
      if (request !== this.latest) return;
      const shown = this.process.snapshot.getSnapshot().process.mode === 'ESTOP';
      if (estop && !shown) this.process.record('ESTOP_BUTTON');
      // 새로고침으로 되살린 비상 정지 화면인데 그 사이 서버에서 풀렸으면 서버를 따릅니다.
      else if (!estop && shown) this.process.reset();
    } catch (error) {
      if (request === this.latest) this.status.set({ kind: 'unreachable', reason: HttpClient.describe(error) });
    }
  }

  private begin(kind: 'stopping' | 'resetting'): number {
    this.status.set({ kind });
    this.latest += 1;
    return this.latest;
  }
}
