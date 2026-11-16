import type { AppConfig } from '../../../config/env';
import { IdSequence } from '../../../shared/lib/IdSequence';
import { Store } from '../../../shared/lib/Store';
import type { Tone } from '../../../shared/ui/tone';
import { BridgeClient } from '../api/BridgeClient';
import { HttpClient } from '../api/HttpClient';
import { OllamaClient } from '../api/OllamaClient';
import type { AnalysisBackend } from '../backend/AnalysisBackend';
import { DemoBackend } from '../backend/DemoBackend';
import { LiveBackend } from '../backend/LiveBackend';
import { AnalysisPolicy } from '../model/AnalysisPolicy';
import { FAILED_RUNS } from '../model/failedRuns';
import { Messages } from '../model/messages';
import { APPROVAL_MESSAGE } from '../model/prompts';
import { RunRecord, type RunView } from '../model/RunRecord';
import type { AnalysisResult, Backend, FailedRun, NewThreadMessage, Route, ThreadMessage } from '../model/types';

export interface LlmSettings {
  readonly ollamaHost: string;
  readonly model: string;
  readonly bridgeHost: string;
  readonly demo: boolean;
}

export interface ConnectionStatus {
  readonly tone: Tone;
  readonly text: string;
}

export interface LlmState {
  readonly settings: LlmSettings;
  readonly runs: readonly RunView[];
  readonly current: number;
  readonly route: Route;
  readonly threads: Readonly<Record<number, readonly ThreadMessage[]>>;
  readonly escalations: number;
  readonly escalationLimit: number;
  readonly rules: readonly string[];
  readonly ollamaStatus: ConnectionStatus;
  readonly bridgeStatus: ConnectionStatus;
  readonly connectionMessage: string;
}

const MESSAGES = {
  demoHint: '시연 모드에서는 저장된 예시 응답을 재생합니다. 실제로 연결하려면 이 페이지를 PC 2에서 열고 시연 모드를 끄세요.',
  connected: '둘 다 연결되었습니다. 시연 모드를 끄면 실제로 주고받습니다.',
  disconnected: '연결되지 않았습니다. 브라우저 보안 정책 때문에 다른 주소로 요청이 막혔을 수 있습니다. PC 1 Ollama는 OLLAMA_HOST=0.0.0.0, OLLAMA_ORIGINS=* 로 띄우고, PC 2에서 claude_bridge.py를 실행하세요.',
} as const;

/**
 * LLM 분석 창의 상태와 동작.
 * Ollama 1차 분석 → 넘김 조건 확인 → Claude Code 2차 진단, 이어서 질문·수정 승인을 처리합니다.
 */
export class LlmService {
  readonly store: Store<LlmState>;

  private readonly records: RunRecord[];
  private readonly ids = new IdSequence();
  private readonly policy: AnalysisPolicy;
  private readonly ollama: OllamaClient;
  private readonly bridge: BridgeClient;
  private readonly demoBackend = new DemoBackend();
  private readonly liveBackend: LiveBackend;

  constructor(config: AppConfig, runs: readonly FailedRun[] = FAILED_RUNS) {
    this.records = runs.map((run) => new RunRecord(run));
    this.policy = new AnalysisPolicy(config.analysis.minConfidence);
    const probe = config.analysis.probeTimeoutMs;
    this.ollama = new OllamaClient(() => ({ host: this.settings.ollamaHost, model: this.settings.model }), config.ollama, probe);
    this.bridge = new BridgeClient(() => this.settings.bridgeHost, config.bridge.timeoutMs, probe);
    this.liveBackend = new LiveBackend(this.ollama, this.bridge);
    this.store = new Store<LlmState>({
      settings: { ollamaHost: config.ollama.host, model: config.ollama.model, bridgeHost: config.bridge.host, demo: config.analysis.demoMode },
      runs: [],
      current: 0,
      route: 'auto',
      threads: {},
      escalations: 0,
      escalationLimit: config.analysis.dailyEscalationLimit,
      rules: this.policy.rules(),
      ollamaStatus: { tone: 'hold', text: 'Ollama 확인 전' },
      bridgeStatus: { tone: 'hold', text: 'Claude Code 확인 전' },
      connectionMessage: MESSAGES.demoHint,
    });
    this.seedFromRecordedRuns([0, 1]);
  }

  /* ───── 설정 · 선택 ───── */

  updateSettings(patch: Partial<LlmSettings>): void {
    this.patch({ settings: { ...this.settings, ...patch } });
  }

  select(index: number): void {
    this.patch({ current: index });
  }

  setRoute(route: Route): void {
    this.patch({ route });
  }

  async probe(): Promise<void> {
    this.patch({ ollamaStatus: { tone: 'wait', text: 'Ollama 확인 중' }, bridgeStatus: { tone: 'wait', text: 'Claude Code 확인 중' } });
    const [models, bridge] = await Promise.allSettled([this.ollama.countModels(), this.bridge.health()]);
    const ok = models.status === 'fulfilled' && bridge.status === 'fulfilled';
    this.patch({
      ollamaStatus: models.status === 'fulfilled' ? { tone: 'go', text: `Ollama 연결 · 모델 ${models.value}개` } : { tone: 'fault', text: 'Ollama 연결 안 됨' },
      bridgeStatus: bridge.status === 'fulfilled' ? { tone: 'go', text: 'Claude Code 브리지 연결' } : { tone: 'fault', text: 'Claude Code 브리지 연결 안 됨' },
      connectionMessage: ok ? MESSAGES.connected : MESSAGES.disconnected,
    });
  }

  /* ───── 분석 흐름 ───── */

  async analyze(): Promise<void> {
    const index = this.state.current, run = this.records[index], model = this.settings.model;
    this.replaceThread(index, []);
    this.append(index, Messages.summarySent(run.summaryText.length, model, this.ollama.numCtx));

    let result: AnalysisResult | null = null, error: string | null = null, ms = 0;
    await this.whileTyping(index, 'Ollama', async () => {
      try {
        ({ value: result, ms } = await this.backend.analyze(run));
      } catch (e) {
        error = HttpClient.describe(e);
      }
    });

    const validation = result ? this.policy.validate(result, run.data.summary) : { ok: false, why: error ?? '형식 오류' };
    if (result) this.append(index, Messages.analysis(result, validation, ms, model));
    else this.append(index, Messages.failure('Ollama 실패', `${error} · 시나리오 판정은 그대로 둡니다.`));

    const reason = this.policy.escalationReason(result, validation, run.data.streak, result ? null : error);
    this.setStatus(run, reason ? 'esc' : 'done');
    if (!reason) {
      this.append(index, Messages.noEscalation());
      return;
    }
    if (this.state.escalations >= this.state.escalationLimit) {
      this.append(index, Messages.escalationCapped(this.state.escalationLimit));
      return;
    }
    this.patch({ escalations: this.state.escalations + 1 });
    this.append(index, Messages.escalated(reason));
    await this.askBackend(index, 'Claude Code', 'Claude Code 실패', ' · Ollama 리포트는 그대로 남습니다.', async () => {
      const { value, ms: took } = await this.backend.escalate(run, result, reason);
      run.session = value.session ?? run.session;
      return Messages.claude(value, took);
    });
  }

  async send(text: string): Promise<void> {
    const question = text.trim();
    if (!question) return;
    const index = this.state.current, run = this.records[index];
    const to: Backend = this.state.route === 'auto' ? (run.session ? 'claude' : 'ollama') : this.state.route;
    this.append(index, { kind: 'user', to, text: question });
    if (to === 'ollama') {
      await this.askBackend(index, 'Ollama', '응답 실패', '', async () => {
        const { value, ms } = await this.backend.askOllama(run, question);
        return { kind: 'ollama', markdown: value, ms, model: this.settings.model };
      });
    } else {
      await this.askBackend(index, 'Claude Code', '응답 실패', '', async () => {
        const { value, ms } = await this.backend.askClaude(run, question);
        return Messages.claude(value, ms);
      });
    }
  }

  async decide(messageId: number, approve: boolean): Promise<void> {
    const index = this.state.current, run = this.records[index];
    this.modify(index, messageId, (m) => (m.kind === 'claude' ? { ...m, decision: approve ? 'approved' : 'rejected' } : m));
    if (!approve) {
      this.append(index, { kind: 'system', text: '계획 거절 · 코드는 그대로입니다' });
      return;
    }
    this.append(index, { kind: 'user', to: 'claude', text: APPROVAL_MESSAGE });
    await this.askBackend(index, 'Claude Code', '수정 실패', '', async () => {
      const { value, ms } = await this.backend.approvePlan(run);
      return Messages.claude(value, ms);
    });
  }


  /* ───── 내부 ───── */

  private get state(): LlmState {
    return this.store.getSnapshot();
  }

  private get settings(): LlmSettings {
    return this.state.settings;
  }

  private get backend(): AnalysisBackend {
    return this.settings.demo ? this.demoBackend : this.liveBackend;
  }


  /** 응답을 기다리는 동안 '입력 중' 줄을 보여 주고, 실패하면 알림을 남깁니다. */
  private async askBackend(index: number, who: string, failTitle: string, failSuffix: string, work: () => Promise<NewThreadMessage>): Promise<void> {
    let message: NewThreadMessage;
    try {
      message = await this.whileTyping(index, who, work);
    } catch (e) {
      message = Messages.failure(failTitle, `${e instanceof Error ? e.message : String(e)}${failSuffix}`);
    }
    this.append(index, message);
  }

  private async whileTyping<T>(index: number, who: string, work: () => Promise<T>): Promise<T> {
    const typingId = this.append(index, Messages.typing(who));
    try {
      return await work();
    } finally {
      this.remove(index, typingId);
    }
  }

  /** 저장된 시연 응답으로 첫 화면의 스레드를 채웁니다(실시간 analyze 와 같은 규칙). */
  private seedFromRecordedRuns(indices: readonly number[]): void {
    const model = this.settings.model;
    let escalations = 0;
    indices.forEach((index) => {
      const run = this.records[index], demo = run.data.demo;
      const validation = this.policy.validate(demo.out, run.data.summary);
      const reason = this.policy.escalationReason(demo.out, validation, run.data.streak, null);
      const thread: NewThreadMessage[] = [
        Messages.summarySent(run.summaryText.length, model, this.ollama.numCtx),
        Messages.analysis(demo.out, validation, demo.ms, model),
      ];
      if (reason) {
        escalations += 1;
        thread.push(Messages.escalated(reason));
        if (demo.claude) {
          thread.push(Messages.claude(demo.claude, demo.claude.ms));
          run.session = demo.claude.session ?? null;
        }
      } else {
        thread.push(Messages.noEscalation());
      }
      run.status = reason ? 'esc' : 'done';
      this.replaceThread(index, thread.map((m) => this.withId(m)));
    });
    this.patch({ escalations, runs: this.records.map((r) => r.toView()) });
  }

  private setStatus(run: RunRecord, status: RunRecord['status']): void {
    run.status = status;
    this.patch({ runs: this.records.map((r) => r.toView()) });
  }

  private withId(message: NewThreadMessage): ThreadMessage {
    return { ...message, id: this.ids.next() } as ThreadMessage;
  }

  private append(index: number, message: NewThreadMessage): number {
    const withId = this.withId(message);
    this.replaceThread(index, [...(this.state.threads[index] ?? []), withId]);
    return withId.id;
  }

  private remove(index: number, id: number): void {
    this.replaceThread(index, (this.state.threads[index] ?? []).filter((m) => m.id !== id));
  }

  private modify(index: number, id: number, fn: (m: ThreadMessage) => ThreadMessage): void {
    this.replaceThread(index, (this.state.threads[index] ?? []).map((m) => (m.id === id ? fn(m) : m)));
  }

  private replaceThread(index: number, messages: readonly ThreadMessage[]): void {
    this.patch({ threads: { ...this.state.threads, [index]: messages } });
  }

  private patch(partial: Partial<LlmState>): void {
    this.store.set({ ...this.state, ...partial });
  }
}
