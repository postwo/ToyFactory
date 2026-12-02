import { Store } from '../shared/lib/Store';
import type { Timers } from '../shared/rosbridge';

/** checking 아직 답을 못 받음 · up 응답함 · down 응답 없음 */
export type LinkHealth = 'checking' | 'up' | 'down';

export interface ServerHealth {
  readonly main: LinkHealth;
  readonly ai: LinkHealth;
}

export interface ServerProbes {
  /** 메인 서버 GET /status */
  readonly main: () => Promise<unknown>;
  /** AI 서버 GET /health */
  readonly ai: () => Promise<unknown>;
}

export const CONNECTION_POLL_MS = 5000;

/**
 * 상단 바의 연결 요약을 위해 메인 서버와 AI 서버를 주기적으로 확인합니다.
 * 어느 탭을 보고 있든, 다른 화면의 '연결 확인' 버튼을 누르지 않아도 갱신됩니다.
 */
export class ConnectionMonitor {
  readonly health = new Store<ServerHealth>({ main: 'checking', ai: 'checking' });

  private stopTimer: (() => void) | null = null;
  private checking = false;

  constructor(private readonly probes: ServerProbes, private readonly timers: Timers, private readonly intervalMs = CONNECTION_POLL_MS) {}

  start(): void {
    if (this.stopTimer) return;
    void this.check();
    this.stopTimer = this.timers.every(this.intervalMs, () => void this.check());
  }

  dispose(): void {
    this.stopTimer?.();
    this.stopTimer = null;
  }

  /** 앞 확인이 끝나지 않았으면 겹쳐 보내지 않습니다. */
  async check(): Promise<void> {
    if (this.checking) return;
    this.checking = true;
    try {
      const [main, ai] = await Promise.allSettled([this.probes.main(), this.probes.ai()]);
      this.health.set({ main: main.status === 'fulfilled' ? 'up' : 'down', ai: ai.status === 'fulfilled' ? 'up' : 'down' });
    } finally {
      this.checking = false;
    }
  }
}
