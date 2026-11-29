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
import { formatTurns, fromStoredTurn, toStoredTurn, turnsOf, unseenByClaude } from '../model/conversation';
import { toFailedRun } from '../model/storedRuns';
import type { AnalysisResult, Backend, FailedRun, NewThreadMessage, Route, StoredRunDetail, ThreadMessage } from '../model/types';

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

const POLL_MS = 3000;
/** AI 서버 켜짐·꺼짐을 다시 확인하는 간격 */
const HEALTH_POLL_MS = 10_000;
/** 질문과 함께 보내는 앞 대화 글자 수 한도. Ollama 는 컨텍스트(num_ctx)가 작아 짧게, Claude 는 AI 서버 한도(12000) 안에서 */
const OLLAMA_CONTEXT_CHARS = 6000;
const CLAUDE_CONTEXT_CHARS = 7000;
const RERUN_TIMEOUT_MS = 10 * 60 * 1000;

const MESSAGES = {
  demoHint: '시연 모드에서는 저장된 예시 응답을 재생합니다. 실제로 연결하려면 이 페이지를 PC 2에서 열고 시연 모드를 끄세요.',
  connected: 'Ollama 와 AI 서버가 연결되었습니다. 주소나 모델을 바꾸면 다시 연결 확인을 누르세요. Claude Code 탭 질문은 AI 서버가 읽기 전용으로 처리합니다(수정 요청에는 계획만 답함).',
  storedLoaded: (n: number) => `AI 서버에서 저장된 실행 ${n}건을 읽었습니다. 분석 전 실행은 프롬프트를 보여 주고, "이 실행 다시 분석" 또는 "Claude로 분석" 으로 분석합니다.`,
  storedFailed: (why: string) => `AI 서버에서 분석 결과를 읽지 못했습니다 (${why}). server/ai_server 를 띄웠는지, .env 의 VITE_AI_SERVER_TOKEN 이 GLR_AI_TOKEN 과 같은지 확인하세요.`,
  noToken: 'VITE_AI_SERVER_TOKEN 이 비어 있어 저장된 분석 결과를 읽을 수 없습니다. .env 에 GLR_AI_TOKEN 과 같은 값을 넣고 대시보드를 다시 띄우세요.',
  noModel: (model: string, names: readonly string[]) => `Ollama 에 모델 ${model} 이 없습니다. 받아 둔 모델: ${names.join(', ') || '없음'}. 모델 칸을 고치고 다시 연결 확인을 누르세요.`,
  aiServerDown: 'AI 서버가 꺼져 있습니다. AI 서버가 켜져 있을 때만 Ollama·Claude Code 를 씁니다. 이 PC 에서 AI 서버(server/ai_server)를 켜면 10 초 안에 다시 연결됩니다.',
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
  /** 지금 끝나기를 기다리는 실행 이름 (같은 실행을 두 번 보지 않게) */
  private readonly watching = new Set<string>();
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
    else void this.connect();
    this.startHealthWatch();
  }

  /**
   * 시연 모드가 아닐 때 시작·새로고침: 저장된 실행을 읽고 Ollama·Claude Code·AI 서버 상태도 바로 확인한다.
   * (2026-11-29: 새로고침하면 "연결 확인" 을 누르기 전까지 Ollama·Claude Code 가 '확인 전' 으로 남았다)
   */
  private async connect(): Promise<void> {
    await this.loadStoredRuns();
    if (!this.settings.demo) await this.probe();
  }

  /* ───── 설정 · 선택 ───── */

  updateSettings(patch: Partial<LlmSettings>): void {
    const demoChanged = patch.demo !== undefined && patch.demo !== this.settings.demo;
    this.patch({ settings: { ...this.settings, ...patch } });
    if (!demoChanged) return;
    if (this.settings.demo) this.showDemoRuns();
    else void this.connect();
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
      details.filter((d) => d.state === 'analyzing').forEach((d) => void this.watch(d.name));   // 분석 중이면 이어서 본다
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
  /**
   * AI 서버가 꺼져 있으면 Ollama·Claude Code 도 쓰지 않는다 (2026-11-29 사용자 요청: AI 서버가 켜져 있을 때만 연결).
   * 상태 줄을 '사용 안 함' 으로 바꾼다.
   */
  private markAiServerDown(): void {
    this.patch({
      ollamaStatus: { tone: 'fault', text: 'Ollama 사용 안 함 (AI 서버 꺼짐)' },
      bridgeStatus: { tone: 'fault', text: 'Claude Code 사용 안 함 (AI 서버 꺼짐)' },
      aiStatus: { tone: 'fault', text: 'AI 서버 연결 안 됨' },
      connectionMessage: MESSAGES.aiServerDown,
    });
  }

  /** 보내기 전에 AI 서버가 켜져 있는지 확인한다. 꺼져 있으면 대화에 알리고 false (시연 모드는 늘 true). */
  private async requireAiServer(index: number): Promise<boolean> {
    if (this.settings.demo) return true;
    try {
      await this.aiServer.health();
      return true;
    } catch {
      this.markAiServerDown();
      this.append(index, { kind: 'notice', tone: 'fault', title: 'AI 서버가 꺼져 있습니다',
        text: 'AI 서버가 켜져 있을 때만 Ollama·Claude Code 에 보냅니다. AI 서버를 켜고 "연결 확인" 을 누르세요.' });
      return false;
    }
  }

  /** 주기적으로 AI 서버만 확인하고, 켜짐·꺼짐이 바뀌면 전체 상태를 다시 확인한다. */
  private startHealthWatch(): void {
    setInterval(() => {
      if (this.settings.demo) return;
      const wasUp = this.state.aiStatus.tone === 'go';
      this.aiServer.health().then(
        () => { if (!wasUp) void this.probe(); },
        () => { if (wasUp || this.state.ollamaStatus.tone === 'go' || this.state.bridgeStatus.tone === 'go') this.markAiServerDown(); },
      );
    }, HEALTH_POLL_MS);
  }

  async probe(): Promise<void> {
    this.patch({
      ollamaStatus: { tone: 'wait', text: 'Ollama 확인 중' },
      bridgeStatus: { tone: 'wait', text: 'Claude Code 확인 중' },
      aiStatus: { tone: 'wait', text: 'AI 서버 확인 중' },
    });
    // AI 서버부터: 꺼져 있으면 Ollama 는 확인하지 않고 둘 다 '사용 안 함'
    if (!this.settings.demo) {
      try {
        await this.aiServer.health();
      } catch {
        this.markAiServerDown();
        return;
      }
    }
    const [models, ai] = await Promise.allSettled([this.ollama.listModels(), this.aiServer.health()]);
    const model = this.ollama.model;
    const hasModel = models.status === 'fulfilled' && models.value.includes(model);
    const claudeOk = ai.status === 'fulfilled' && ai.value.claude_code_available === true;
    const stored = !this.settings.demo && this.records.some((r) => r.isStored);
    this.patch({
      ollamaStatus: models.status !== 'fulfilled' ? { tone: 'fault', text: 'Ollama 연결 안 됨' }
        : hasModel ? { tone: 'go', text: `Ollama 연결 · ${model}` }
          : { tone: 'wait', text: `Ollama 연결 · 모델 ${model} 없음` },
      // Claude Code 는 이 PC 의 AI 서버가 부른다 (claude_bridge.py 는 아직 없음)
      bridgeStatus: ai.status !== 'fulfilled' ? { tone: 'fault', text: 'Claude Code 확인 불가 (AI 서버 꺼짐)' }
        : claudeOk ? { tone: 'go', text: 'Claude Code 사용 가능' } : { tone: 'fault', text: 'Claude Code 사용 불가' },
      // 저장된 실행을 이미 읽었으면 그 건수를 그대로 보여 준다
      aiStatus: ai.status !== 'fulfilled' ? { tone: 'fault', text: 'AI 서버 연결 안 됨' }
        : stored ? { tone: 'go', text: `AI 서버 결과 ${this.records.length}건` } : { tone: 'go', text: 'AI 서버 연결' },
      connectionMessage: models.status === 'fulfilled' && ai.status === 'fulfilled'
        ? (!hasModel ? MESSAGES.noModel(model, models.value) : stored ? MESSAGES.storedLoaded(this.records.length) : MESSAGES.connected)
        : MESSAGES.disconnected,
    });
  }

  /* ───── 분석 흐름 ───── */

  async analyze(): Promise<void> {
    const index = this.state.current, run = this.records[index], model = this.settings.model;
    if (!run) return;
    if (run.isStored) {
      await this.rerun(false);
      return;
    }
    if (!(await this.requireAiServer(index))) return;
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
    if (!(await this.requireAiServer(index))) return;
    const to: Backend = this.state.route === 'auto' ? (run.session ? 'claude' : 'ollama') : this.state.route;
    // 두 탭이 같은 대화를 이어서 보게: 지금까지의 질문·답변을 함께 보낸다 (Claude 는 못 본 것만)
    const turns = turnsOf(this.state.threads[index] ?? []);
    const context = to === 'ollama'
      ? formatTurns(turns, OLLAMA_CONTEXT_CHARS)
      : formatTurns(unseenByClaude(turns, run.session !== null), CLAUDE_CONTEXT_CHARS);
    this.append(index, { kind: 'user', to, text: question });
    if (to === 'ollama') {
      await this.askBackend(index, 'Ollama', '응답 실패', '', async () => {
        const { value, ms } = await this.backend.askOllama(run, question, context);
        return { kind: 'ollama', markdown: value, ms, model: this.settings.model };
      });
    } else {
      await this.askBackend(index, 'Claude Code', '응답 실패', '', async () => {
        const { value, ms } = await this.backend.askClaude(run, question, context);
        run.session = value.session ?? run.session;   // 다음 질문은 같은 대화로 이어간다
        return Messages.claude(value, ms);
      });
    }
    if (run.isStored && !this.settings.demo) this.moveToTop(run.data.dir);
  }

  /**
   * 방금 대화한 저장된 실행을 목록 맨 위로 (AI 서버 목록도 대화 시각을 최근 변경으로 본다).
   * 대화는 목록 위치로 저장돼 있어 함께 옮긴다. 다른 실행의 답을 기다리는 중이면 위치가 바뀌면 안 되므로 옮기지 않는다
   * (다음 "결과 새로 읽기"·새로고침 때 맨 위로 온다).
   */
  private moveToTop(name: string): void {
    const from = this.records.findIndex((r) => r.data.dir === name);
    if (from <= 0) return;
    const waiting = Object.values(this.state.threads).some((t) => t.some((m) => m.kind === 'typing'));
    if (waiting) return;
    const order = [from, ...this.records.map((_, i) => i).filter((i) => i !== from)];
    const currentName = this.records[this.state.current]?.data.dir;
    this.records = order.map((i) => this.records[i]);
    const threads: Record<number, readonly ThreadMessage[]> = {};
    order.forEach((old, i) => { if (this.state.threads[old]) threads[i] = this.state.threads[old]; });
    const current = Math.max(0, this.records.findIndex((r) => r.data.dir === currentName));
    this.patch({ runs: this.records.map((r) => r.toView()), threads, current });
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

  /** 증거 사진 (AI 서버에서 토큰을 붙여 받아 blob: 주소로). 다 쓰면 URL.revokeObjectURL. */
  evidenceImageUrl(run: string, file: string): Promise<string> {
    return this.aiServer.evidenceImageUrl(run, file);
  }

  /**
   * 저장된 실행을 AI 서버에서 다시 분석합니다 (POST /runs/<실행>/analyze, 백그라운드).
   * claude=false: 평소 규칙 (Ollama → 넘김 조건이면 Claude Code). claude=true: 사람이 요청한 Claude Code 분석.
   * 끝날 때까지 POLL_MS 마다 상태를 보고, 끝나면 그 실행의 카드를 새 결과로 바꿉니다.
   */
  async rerun(claude: boolean): Promise<void> {
    const index = this.state.current, run = this.records[index];
    if (!run?.isStored) return;
    const name = run.data.dir;
    const who = claude ? 'Claude Code' : 'Ollama (넘김 조건이면 Claude Code)';
    try {
      await this.aiServer.analyzeRun(name, claude);
    } catch (e) {
      this.append(index, { kind: 'system', text: `다시 분석을 시작하지 못했습니다: ${HttpClient.describe(e)}` });
      return;
    }
    // 카드도 "분석 중" 으로 바꿔 버튼을 막는다 (그다음 안내를 붙인다)
    this.replaceRecord(name, { ...run.data.stored!, state: 'analyzing', state_reason: `${who} 분석 중` }, true);
    this.append(index, { kind: 'system', text: `${who} 로 다시 분석 중입니다 (로그를 다시 읽어 프롬프트·증거 사진도 새로 만듭니다).` });
    await this.watch(name);
  }

  /**
   * 분석 중인 실행을 끝날 때까지 POLL_MS 마다 확인하고, 끝나면 카드를 새 결과로 바꿉니다.
   * 목록을 다시 읽을 때(새로고침 포함) 분석 중인 실행도 이것으로 이어서 봅니다
   * (2026-11-29: 분석 중에 목록을 다시 읽자 확인이 끊겨 끝난 뒤에도 "분석 중" 으로 남았다).
   */
  private async watch(name: string): Promise<void> {
    if (this.watching.has(name)) return;
    this.watching.add(name);
    try {
      const deadline = Date.now() + RERUN_TIMEOUT_MS;
      while (Date.now() < deadline) {
        await new Promise((r) => setTimeout(r, POLL_MS));
        if (this.settings.demo || !this.records.some((r) => r.data.dir === name)) return;   // 목록에서 사라짐
        let detail;
        try {
          detail = await this.aiServer.getRun(name);
        } catch {
          continue;   // 잠깐 연결이 안 되면 다음 확인에서 다시
        }
        if (detail.state === 'analyzing') continue;
        this.replaceRecord(name, detail, true);
        return;
      }
      const at = this.records.findIndex((r) => r.data.dir === name);
      if (at >= 0) this.append(at, { kind: 'system', text: '10분이 지나도 분석이 끝나지 않았습니다. "결과 새로 읽기" 로 나중에 확인하세요.' });
    } finally {
      this.watching.delete(name);
    }
  }

  /** 사람 메모(비상정지 이유 등)를 남기고, 다시 만든 프롬프트·상태로 카드를 바꿉니다. 성공하면 true. */
  async addNote(text: string, kind: 'estop_reason' | 'note', item?: string | null): Promise<boolean> {
    const index = this.state.current, run = this.records[index];
    if (!run?.isStored || !text.trim()) return false;
    const name = run.data.dir;
    try {
      await this.aiServer.addNote(name, text.trim(), kind, item);
      this.replaceRecord(name, await this.aiServer.getRun(name), true);
      const at = this.records.findIndex((r) => r.data.dir === name);
      if (at >= 0) this.append(at, { kind: 'system', text: `${kind === 'estop_reason' ? '비상정지 이유' : '메모'}를 실행 로그에 남겼습니다: "${text.trim()}" · 결과 카드의 사람 메모에 보입니다. 프롬프트를 다시 만들었으니 "다시 분석" 을 누르면 반영됩니다.` });
      return true;
    } catch (e) {
      this.append(index, { kind: 'system', text: `메모를 남기지 못했습니다: ${HttpClient.describe(e)}` });
      return false;
    }
  }

  /** 이름이 같은 실행의 저장 결과를 바꿉니다. withThread 면 그 실행의 대화도 새 결과로 다시 채웁니다. */
  private replaceRecord(name: string, detail: StoredRunDetail, withThread = false): void {
    const at = this.records.findIndex((r) => r.data.dir === name);
    if (at < 0) return;
    this.records[at] = new RunRecord(toFailedRun(detail));
    const runs = this.records.map((r) => r.toView());
    if (!withThread) {
      this.patch({ runs });
      return;
    }
    const thread = this.storedThread(this.records[at]);
    if (detail.state !== 'analyzing') thread.push({ kind: 'system', text: `다시 분석 끝 · 상태 ${detail.state ?? '?'}` });
    this.patch({ runs, threads: { ...this.state.threads, [at]: thread.map((m) => this.withId(m)) } });
  }

  private storedThread(run: RunRecord): NewThreadMessage[] {
    const stored = run.data.stored;
    if (!stored) return [];
    // 분석 시각은 분석 결과 카드 오른쪽 위에 보인다 (2026-11-29 사용자 요청: 맨 위 안내 줄에서 옮김)
    const thread: NewThreadMessage[] = [{ kind: 'stored', detail: stored }];
    if (stored.fix_md) thread.push({ kind: 'fix', markdown: stored.fix_md });
    // 저장된 대화 (results/chat.jsonl): 새로고침해도 이어서 보고, Claude Code 는 마지막 세션으로 이어간다
    const chat = stored.chat ?? [];
    if (chat.length) {
      thread.push({ kind: 'system', text: `저장된 대화 ${chat.length}개 · ${run.runDir}/results/chat.jsonl` });
      thread.push(...chat.map(fromStoredTurn));
      const session = [...chat].reverse().find((t) => t.who === 'claude' && t.session)?.session;
      if (session && !run.session) run.session = session;
    }
    return thread;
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
      if (run.isStored) threads[index] = this.storedThread(run).map((m) => this.withId(m));
    });
    this.patch({ runs: records.map((r) => r.toView()), current: 0, threads, escalations: 0, aiStatus, connectionMessage });
  }

  private setStatus(run: RunRecord, status: RunRecord['status']): void {
    run.status = status;
    this.patch({ runs: this.records.map((r) => r.toView()) });
  }

  private withId(message: NewThreadMessage): ThreadMessage {
    return { at: new Date().toISOString(), ...message, id: this.ids.next() } as ThreadMessage;
  }

  private append(index: number, message: NewThreadMessage): number {
    const withId = this.withId(message);
    this.replaceThread(index, [...(this.state.threads[index] ?? []), withId]);
    this.saveTurn(index, withId);
    return withId.id;
  }

  /** 저장된 실행의 질문·답변은 실행 폴더에도 남긴다 (새로고침해도 대화가 남게). 실패하면 화면에 알린다 */
  private saveTurn(index: number, message: ThreadMessage): void {
    const run = this.records[index], turn = toStoredTurn(message);
    if (!turn || !run?.isStored || this.settings.demo) return;
    this.aiServer.saveChat(run.data.dir, turn).catch((e: unknown) => {
      const at = this.records.findIndex((r) => r.data.dir === run.data.dir);
      if (at >= 0) this.append(at, { kind: 'system', text: `대화를 저장하지 못했습니다 (새로고침하면 이 줄은 사라집니다): ${HttpClient.describe(e)}` });
    });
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
