import type { AppConfig } from '../../../config/env';
import { IdSequence } from '../../../shared/lib/IdSequence';
import { Store } from '../../../shared/lib/Store';
import type { Tone } from '../../../shared/ui/tone';
import { AiServerClient } from '../api/AiServerClient';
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
import { toFailedRun } from '../model/storedRuns';
import type { AnalysisResult, Backend, FailedRun, NewThreadMessage, Route, ThreadMessage } from '../model/types';

export interface LlmSettings {
  readonly ollamaHost: string;
  readonly model: string;
  readonly bridgeHost: string;
  /** 저장된 분석 결과를 주는 AI 서버 (시연 모드를 끄면 읽음) */
  readonly aiServerHost: string;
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
  readonly aiStatus: ConnectionStatus;
  readonly connectionMessage: string;
}

const MESSAGES = {
  demoHint: '시연 모드에서는 저장된 예시 응답을 재생합니다. 실제로 연결하려면 이 페이지를 PC 2에서 열고 시연 모드를 끄세요.',
  connected: 'Ollama 와 AI 서버가 연결되었습니다. 주소나 모델을 바꾸면 다시 연결 확인을 누르세요. Claude Code 탭 질문은 AI 서버가 읽기 전용으로 처리합니다(수정 요청에는 계획만 답함).',
  storedLoaded: (n: number) => `AI 서버에서 저장된 분석 결과 ${n}건을 읽었습니다. 분석을 다시 하려면 터미널에서 python3 -m analysis.analyze runs/<실행> 을 실행한 뒤 "결과 새로 읽기"를 누르세요.`,
  storedFailed: (why: string) => `AI 서버에서 분석 결과를 읽지 못했습니다 (${why}). server/ai_server 를 띄웠는지, .env 의 VITE_AI_SERVER_TOKEN 이 GLR_AI_TOKEN 과 같은지 확인하세요.`,
  noToken: 'VITE_AI_SERVER_TOKEN 이 비어 있어 저장된 분석 결과를 읽을 수 없습니다. .env 에 GLR_AI_TOKEN 과 같은 값을 넣고 대시보드를 다시 띄우세요.',
  noModel: (model: string, names: readonly string[]) => `Ollama 에 모델 ${model} 이 없습니다. 받아 둔 모델: ${names.join(', ') || '없음'}. 모델 칸을 고치고 다시 연결 확인을 누르세요.`,
  disconnected: '연결되지 않았습니다. 브라우저 보안 정책 때문에 다른 주소로 요청이 막혔을 수 있습니다. Ollama PC 는 OLLAMA_HOST=0.0.0.0, OLLAMA_ORIGINS=* 로 띄우고, 이 PC 에서 AI 서버(server/ai_server)를 실행하세요.',
} as const;

/**
 * LLM 분석 창의 상태와 동작.
 * Ollama 1차 분석 → 넘김 조건 확인 → Claude Code 2차 진단, 이어서 질문·수정 승인을 처리합니다.
 */
export class LlmService {
  readonly store: Store<LlmState>;

  private records: RunRecord[];
  private readonly demoRuns: readonly FailedRun[];
  private readonly ids = new IdSequence();
  private readonly policy: AnalysisPolicy;
  private readonly ollama: OllamaClient;
  private readonly bridge: BridgeClient;
  private readonly aiServer: AiServerClient;
  private readonly demoBackend = new DemoBackend();
  private readonly liveBackend: LiveBackend;

  constructor(config: AppConfig, runs: readonly FailedRun[] = FAILED_RUNS) {
    this.demoRuns = runs;
    this.records = config.analysis.demoMode ? runs.map((run) => new RunRecord(run)) : [];
    this.policy = new AnalysisPolicy(config.analysis.minConfidence);
    const probe = config.analysis.probeTimeoutMs;
    this.ollama = new OllamaClient(() => ({ host: this.settings.ollamaHost, model: this.settings.model }), config.ollama, probe);
    this.bridge = new BridgeClient(() => this.settings.bridgeHost, config.bridge.timeoutMs, probe);
    this.aiServer = new AiServerClient(() => this.settings.aiServerHost, config.aiServer, probe);
    this.liveBackend = new LiveBackend(this.ollama, this.bridge, this.aiServer);
    this.store = new Store<LlmState>({
      settings: { ollamaHost: config.ollama.host, model: config.ollama.model, bridgeHost: config.bridge.host, aiServerHost: config.aiServer.host, demo: config.analysis.demoMode },
      runs: [],
      current: 0,
      route: 'auto',
      threads: {},
      escalations: 0,
      escalationLimit: config.analysis.dailyEscalationLimit,
      rules: this.policy.rules(),
      ollamaStatus: { tone: 'hold', text: 'Ollama 확인 전' },
      bridgeStatus: { tone: 'hold', text: 'Claude Code 확인 전' },
      aiStatus: { tone: 'hold', text: 'AI 서버 확인 전' },
      connectionMessage: MESSAGES.demoHint,
    });
    if (config.analysis.demoMode) this.seedFromRecordedRuns([0, 1]);
    else void this.loadStoredRuns();
  }

  /* ───── 설정 · 선택 ───── */

  updateSettings(patch: Partial<LlmSettings>): void {
    const demoChanged = patch.demo !== undefined && patch.demo !== this.settings.demo;
    this.patch({ settings: { ...this.settings, ...patch } });
    if (!demoChanged) return;
    if (this.settings.demo) this.showDemoRuns();
    else void this.loadStoredRuns();
  }

  /** 시연 모드가 아닐 때: AI 서버(GET /runs)에서 저장된 분석 결과를 읽어 실행 목록을 바꿉니다. */
  async loadStoredRuns(): Promise<void> {
    if (!this.aiServer.hasToken) {
      this.resetRuns([], { tone: 'fault', text: 'AI 서버 토큰 없음' }, MESSAGES.noToken);
      return;
    }
    this.patch({ aiStatus: { tone: 'wait', text: 'AI 서버 결과 읽는 중' } });
    try {
      const items = await this.aiServer.listRuns();
      const details = await Promise.all(items.map((item) => this.aiServer.getRun(item.name)));
      if (this.settings.demo) return;   // 읽는 동안 시연 모드로 바꿨으면 버린다
      this.resetRuns(details.map((d) => new RunRecord(toFailedRun(d))), { tone: 'go', text: `AI 서버 결과 ${details.length}건` },
        MESSAGES.storedLoaded(details.length));
    } catch (e) {
      if (this.settings.demo) return;
      this.resetRuns([], { tone: 'fault', text: 'AI 서버 연결 안 됨' }, MESSAGES.storedFailed(HttpClient.describe(e)));
    }
  }

  select(index: number): void {
    this.patch({ current: index });
  }

  setRoute(route: Route): void {
    this.patch({ route });
  }

  /** 입력 칸의 지금 값으로 다시 확인합니다 (Ollama 주소·모델, AI 서버 주소). */
  async probe(): Promise<void> {
    this.patch({
      ollamaStatus: { tone: 'wait', text: 'Ollama 확인 중' },
      bridgeStatus: { tone: 'wait', text: 'Claude Code 확인 중' },
      aiStatus: { tone: 'wait', text: 'AI 서버 확인 중' },
    });
    const [models, ai] = await Promise.allSettled([this.ollama.listModels(), this.aiServer.health()]);
    const model = this.ollama.model;
    const hasModel = models.status === 'fulfilled' && models.value.includes(model);
    const claudeOk = ai.status === 'fulfilled' && ai.value.claude_code_available === true;
    this.patch({
      ollamaStatus: models.status !== 'fulfilled' ? { tone: 'fault', text: 'Ollama 연결 안 됨' }
        : hasModel ? { tone: 'go', text: `Ollama 연결 · ${model}` }
          : { tone: 'wait', text: `Ollama 연결 · 모델 ${model} 없음` },
      // Claude Code 는 이 PC 의 AI 서버가 부른다 (claude_bridge.py 는 아직 없음)
      bridgeStatus: ai.status !== 'fulfilled' ? { tone: 'fault', text: 'Claude Code 확인 불가 (AI 서버 꺼짐)' }
        : claudeOk ? { tone: 'go', text: 'Claude Code 사용 가능' } : { tone: 'fault', text: 'Claude Code 사용 불가' },
      aiStatus: ai.status === 'fulfilled' ? { tone: 'go', text: 'AI 서버 연결' } : { tone: 'fault', text: 'AI 서버 연결 안 됨' },
      connectionMessage: models.status === 'fulfilled' && ai.status === 'fulfilled'
        ? (hasModel ? MESSAGES.connected : MESSAGES.noModel(model, models.value))
        : MESSAGES.disconnected,
    });
  }

  /* ───── 분석 흐름 ───── */

  async analyze(): Promise<void> {
    const index = this.state.current, run = this.records[index], model = this.settings.model;
    if (!run) return;
    if (run.isStored) {
      this.append(index, { kind: 'system', text: `저장된 실행은 터미널에서 다시 분석합니다: python3 -m analysis.analyze ${run.runDir} → "결과 새로 읽기"` });
      return;
    }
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
    const index = this.state.current, run = this.records[index];
    if (!question || !run) return;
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
        run.session = value.session ?? run.session;   // 다음 질문은 같은 대화로 이어간다
        return Messages.claude(value, ms);
      });
    }
  }

  async decide(messageId: number, approve: boolean): Promise<void> {
    const index = this.state.current, run = this.records[index];
    if (!run) return;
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
      const run = this.records[index], demo = run?.data.demo;
      if (!demo) return;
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

  private showDemoRuns(): void {
    this.resetRuns(this.demoRuns.map((run) => new RunRecord(run)), { tone: 'hold', text: 'AI 서버 확인 전' }, MESSAGES.demoHint);
    this.seedFromRecordedRuns([0, 1]);
  }

  /** 실행 목록을 바꾸고, 저장된 실행이면 분석 결과로 스레드를 채웁니다. */
  private resetRuns(records: RunRecord[], aiStatus: ConnectionStatus, connectionMessage: string): void {
    this.records = records;
    const threads: Record<number, readonly ThreadMessage[]> = {};
    records.forEach((run, index) => {
      const stored = run.data.stored;
      if (!stored) return;
      const thread: NewThreadMessage[] = [
        { kind: 'system', text: stored.analyzed_at
          ? `저장된 분석 결과 · ${run.runDir}/results/analysis.json · ${new Date(stored.analyzed_at).toLocaleString()}`
          : `아직 분석하지 않은 실행 · ${run.runDir} · 상태 ${stored.state ?? '?'}` },
        { kind: 'stored', detail: stored },
      ];
      if (stored.fix_md) thread.push({ kind: 'fix', markdown: stored.fix_md });
      threads[index] = thread.map((m) => this.withId(m));
    });
    this.patch({ runs: records.map((r) => r.toView()), current: 0, threads, escalations: 0, aiStatus, connectionMessage });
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
