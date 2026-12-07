import { useStore } from '../../../shared/hooks/useStore';
import { Panel, Pill, type PillKind } from '../../../shared/ui';
import type { EventCode } from '../domain/events';
import { logRows, PRIORITY_RULES, type LogRow } from '../domain/engineer';
import type { ReceptionRow } from '../domain/reception';
import type { ConnectionState } from '../../../shared/rosbridge';
import { FRAME_RATE } from '../domain/frameRate';
import { LATENCY_WARN_MS } from '../domain/metrics';
import type { FrameRateSnapshot } from '../service/FrameRateMonitor';
import type { MetricSnapshot } from '../service/MetricMonitor';
import type { TrendPoint } from '../service/TwinMonitor';
import { useProcessServices } from './ProcessContext';
import { TimelinePanel } from './TimelinePanel';
import { trendSegments } from './TwinPanel';
import './process.css';

const RATE_HINT: Readonly<Record<FrameRateSnapshot['state'], string>> = {
  waiting: '아직 받지 못함',
  measuring: '재는 중',
  ok: `설정 ${FRAME_RATE.nominalFps} · ${FRAME_RATE.warnBelowFps} 미만이면 경고`,
  low: `경고 · ${FRAME_RATE.warnBelowFps} 미만`,
  stopped: '끊김',
};

type SignalState = MetricSnapshot['state'] | FrameRateSnapshot['state'];

const STATE_PILL: Readonly<Record<SignalState, readonly [PillKind, string]>> = {
  waiting: ['idle', '… 대기'],
  measuring: ['wait', '재는 중'],
  ok: ['ok', '✓ 정상'],
  warn: ['fail', '! 경고'],
  low: ['fail', '! 경고'],
  stopped: ['fail', '✕ 끊김'],
};

function StatePill({ state }: { readonly state: SignalState }) {
  const [kind, text] = STATE_PILL[state];
  return <Pill kind={kind}>{text}</Pill>;
}

interface MetricRowProps {
  readonly label: string;
  readonly text: string;
  readonly hint: string;
  readonly state: SignalState;
  readonly trend: readonly TrendPoint[];
  readonly now: number;
  /** 그래프 가운데 점선의 값. 그래프는 0 부터 이 값의 두 배까지입니다. */
  readonly middle: number;
}

function MetricRow({ label, text, hint, state, trend, now, middle }: MetricRowProps) {
  return (
    <div className={isWarning(state) ? 'mrow warn' : 'mrow'}>
      <span className="mn">{label}<small>{hint}</small></span>
      <span className="mv">{text}</span>
      <svg viewBox="0 0 100 30" preserveAspectRatio="none" role="img" aria-label={`${label} 최근 1분 추이`}>
        <line x1="0" x2="100" y1="15" y2="15" />
        {trendSegments(trend, now, middle).map((segment) => <polyline key={segment} points={segment} />)}
      </svg>
      <StatePill state={state} />
    </div>
  );
}

const isWarning = (state: string) => state === 'warn' || state === 'low' || state === 'stopped';

export function LineErrorCell({ state, value, hint, now, trend }: MetricSnapshot) {
  // 오차는 -1~1 이라 1 을 더해 가운데 점선이 중앙(0)이 되게 그립니다.
  const shifted = trend.map((point) => ({ ...point, value: point.value === null ? null : point.value + 1 }));
  const text = value === null ? '—' : `${value > 0 ? '+' : ''}${value.toFixed(2)}`;
  return <MetricRow label="라인 오차" text={text} hint={hint} state={state} trend={shifted} now={now} middle={1} />;
}

export function LatencyCell({ state, value, hint, now, trend }: MetricSnapshot) {
  const text = value === null ? '—' : `${Math.round(value)} ms`;
  return <MetricRow label="YOLO 지연" text={text} hint={hint} state={state} trend={trend} now={now} middle={LATENCY_WARN_MS} />;
}

export function CameraRateCell({ state, fps, now, trend }: FrameRateSnapshot) {
  return (
    <MetricRow
      label="FR5 카메라 fps" text={fps === null ? '—' : fps.toFixed(1)} hint={RATE_HINT[state]} state={state}
      trend={trend} now={now} middle={FRAME_RATE.warnBelowFps}
    />
  );
}

interface MetricsPanelProps {
  readonly line: MetricSnapshot;
  readonly latency: MetricSnapshot;
  readonly camera: FrameRateSnapshot;
}

export function MetricsPanel({ line, latency, camera }: MetricsPanelProps) {
  return (
    <Panel title="주행·인식 지표" note="최근 1분 · 점선 = 기준" className="metrics">
      <LineErrorCell {...line} />
      <LatencyCell {...latency} />
      <CameraRateCell {...camera} />
    </Panel>
  );
}

/** 카메라 옆(2행 오른쪽): 주행·인식 지표 */
export function DriveMetrics() {
  const { lineError, latency, cameraRate } = useProcessServices();
  return (
    <MetricsPanel
      line={useStore(lineError.snapshot)} latency={useStore(latency.snapshot)} camera={useStore(cameraRate.snapshot)}
    />
  );
}

/** 화면에서는 뺐지만 규칙 표시는 남겨 둡니다. */
export function PriorityPanel({ active }: { readonly active: number | null }) {
  return (
    <section className="p-card p-panel">
      <h3>우선순위 — 지금 이기는 규칙</h3>
      <ol className="p-rules">
        {PRIORITY_RULES.map((rule, i) => (
          <li key={rule.label} className={active === i + 1 ? 'on' : undefined} aria-current={active === i + 1 || undefined}>
            <b>{i + 1}</b><span>{rule.label}</span><small>{rule.scope}</small>
          </li>
        ))}
      </ol>
    </section>
  );
}

const RECEPTION_PILL = { waiting: ['idle', '… 대기'], ok: ['ok', '✓ 정상'], lost: ['fail', '✕ 끊김'] } as const;

interface ReceptionPanelProps {
  readonly rows: readonly ReceptionRow[];
  readonly connection: ConnectionState;
}

export function ReceptionPanel({ rows, connection }: ReceptionPanelProps) {
  return (
    <Panel
      title="데이터 수신 상태" className="topics"
      note={`마지막 수신 / 끊김 기준${connection !== 'open' ? ' · rosbridge 연결 안 됨' : ''}`}
    >
      <ul className="topic-list">
        {rows.map((row) => {
          const [kind, text] = RECEPTION_PILL[row.state];
          return (
            <li key={row.name} className="topic">
              <span className="tn" title={row.name}>{row.name}{row.unityInput && <em>Unity 입력</em>}</span>
              <span className="age">
                {row.ageS === null ? '—' : `${row.ageS.toFixed(1)} s`}{row.onDemand ? ' 전 · 누를 때만' : ` / ${row.limitS.toFixed(1)} s`}
              </span>
              <Pill kind={kind}>{text}</Pill>
            </li>
          );
        })}
      </ul>
    </Panel>
  );
}

function LiveReception() {
  const { reception } = useProcessServices();
  return <ReceptionPanel rows={useStore(reception.rows)} connection={useStore(reception.connection)} />;
}

const FAIL_CODES: ReadonlySet<EventCode> = new Set<EventCode>(['PACK_CHECK_FAIL', 'PACK_FAIL', 'MATCH_FAIL', 'ESTOP_BUTTON', 'TWIN_STALE']);
const OK_CODES: ReadonlySet<EventCode> = new Set<EventCode>(['KITTING_DONE', 'PACK_OK', 'MATCH_OK', 'ALL_SKEWERED', 'DONE']);

const codeKind = (code: EventCode): PillKind => (FAIL_CODES.has(code) ? 'fail' : OK_CODES.has(code) ? 'ok' : 'wait');

export function EventLogPanel({ rows }: { readonly rows: readonly LogRow[] }) {
  return (
    <Panel
      title="상태 전이 로그" note="/state_event · 최신 순" className="logpanel"
      aside={<span className="note mono">{rows.length}건</span>}
    >
      <ul className="log">
        {rows.length === 0 && <li className="log-empty">아직 기록 없음 — 시작하면 여기에 쌓여요</li>}
        {rows.map((row, i) => (
          // 같은 시각에 같은 코드가 올 수 있어 뒤에서부터 센 번호를 함께 씁니다.
          <li key={`${rows.length - i}-${row.code}`}>
            <time>{row.time}</time>
            <Pill kind={codeKind(row.code)} code>{row.code}</Pill>
            <span>{row.text}</span>
          </li>
        ))}
      </ul>
    </Panel>
  );
}

/** 실시간 관제 아래쪽 진단 칸: 타임라인(전체 너비) · 수신 상태 | 로그 */
export function DiagnosticPanels() {
  const { store } = useProcessServices();
  const { process, history } = useStore(store.snapshot);
  return (
    <>
      <TimelinePanel />
      <LiveReception />
      <EventLogPanel rows={logRows(history, process.startedAt)} />
    </>
  );
}
