import type { ReactNode } from 'react';
import { useStore } from '../../../shared/hooks/useStore';
import { activeRule, logRows, PRIORITY_RULES, type LogRow } from '../domain/engineer';
import type { ReceptionRow } from '../domain/reception';
import type { ConnectionState } from '../../../shared/rosbridge';
import { FRAME_RATE } from '../domain/frameRate';
import { LATENCY_WARN_MS } from '../domain/metrics';
import type { FrameRateSnapshot } from '../service/FrameRateMonitor';
import type { MetricSnapshot } from '../service/MetricMonitor';
import type { TrendPoint } from '../service/TwinMonitor';
import { useProcessServices } from './ProcessContext';
import { TimelinePanel } from './TimelinePanel';
import { trendSegments, TwinPanel } from './TwinPanel';
import './process.css';

const RATE_HINT: Readonly<Record<FrameRateSnapshot['state'], string>> = {
  waiting: '아직 받지 못함',
  measuring: '재는 중',
  ok: `${FRAME_RATE.warnBelowFps} 미만이면 경고`,
  low: `경고 · ${FRAME_RATE.warnBelowFps} 미만`,
  stopped: '끊김',
};

interface MetricCellProps {
  readonly label: string;
  readonly text: string;
  readonly hint: string;
  readonly warn: boolean;
  readonly trend: readonly TrendPoint[];
  readonly now: number;
  /** 그래프 가운데 점선의 값. 그래프는 0 부터 이 값의 두 배까지입니다. */
  readonly middle: number;
}

function MetricCell({ label, text, hint, warn, trend, now, middle }: MetricCellProps) {
  return (
    <div className={warn ? 'warn' : undefined}>
      <span>{label}</span>
      <b>{text}</b>
      <small>{hint}</small>
      <svg viewBox="0 0 100 30" preserveAspectRatio="none" role="img" aria-label={`${label} 최근 1분 추이`}>
        <line x1="0" x2="100" y1="15" y2="15" />
        {trendSegments(trend, now, middle).map((segment) => <polyline key={segment} points={segment} />)}
      </svg>
    </div>
  );
}

const isWarning = (state: string) => state === 'warn' || state === 'low' || state === 'stopped';

export function LineErrorCell({ state, value, hint, now, trend }: MetricSnapshot) {
  // 오차는 -1~1 이라 1 을 더해 가운데 점선이 중앙(0)이 되게 그립니다.
  const shifted = trend.map((point) => ({ ...point, value: point.value === null ? null : point.value + 1 }));
  const text = value === null ? '—' : `${value > 0 ? '+' : ''}${value.toFixed(2)}`;
  return <MetricCell label="라인 오차" text={text} hint={hint} warn={isWarning(state)} trend={shifted} now={now} middle={1} />;
}

export function LatencyCell({ state, value, hint, now, trend }: MetricSnapshot) {
  const text = value === null ? '—' : `${Math.round(value)} ms`;
  return (
    <MetricCell
      label="YOLO 지연" text={text} hint={hint} warn={isWarning(state)} trend={trend} now={now} middle={LATENCY_WARN_MS}
    />
  );
}

export function CameraRateCell({ state, fps, now, trend }: FrameRateSnapshot) {
  return (
    <MetricCell
      label="FR5 카메라 fps" text={fps === null ? '—' : fps.toFixed(1)} hint={RATE_HINT[state]} warn={isWarning(state)}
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
    <section className="p-card p-panel">
      <h3>주행·인식 지표 <small>최근 1분</small></h3>
      <div className="p-metrics">
        <LineErrorCell {...line} />
        <LatencyCell {...latency} />
        <CameraRateCell {...camera} />
      </div>
    </section>
  );
}

function LiveMetrics() {
  const { lineError, latency, cameraRate } = useProcessServices();
  return (
    <MetricsPanel
      line={useStore(lineError.snapshot)} latency={useStore(latency.snapshot)} camera={useStore(cameraRate.snapshot)}
    />
  );
}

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

const RECEPTION_TEXT = { waiting: '대기', ok: '정상', lost: '끊김' } as const;

interface ReceptionPanelProps {
  readonly rows: readonly ReceptionRow[];
  readonly connection: ConnectionState;
}

export function ReceptionPanel({ rows, connection }: ReceptionPanelProps) {
  return (
    <section className="p-card p-panel">
      <h3>
        데이터 수신 상태
        <small>마지막 수신 / 끊김 기준{connection !== 'open' && ' · rosbridge 연결 안 됨'}</small>
      </h3>
      <ul className="p-rows p-reception">
        {rows.map((row) => (
          <li key={row.name}>
            <code>{row.name}</code>
            {row.unityInput && <em>Unity 입력</em>}
            <span>{row.ageS === null ? '—' : `${row.ageS.toFixed(1)} s`} / {row.limitS.toFixed(1)} s</span>
            <b className={`is-${row.state}`}>{RECEPTION_TEXT[row.state]}</b>
          </li>
        ))}
      </ul>
    </section>
  );
}

function LiveReception() {
  const { reception } = useProcessServices();
  return <ReceptionPanel rows={useStore(reception.rows)} connection={useStore(reception.connection)} />;
}

export function EventLogPanel({ rows }: { readonly rows: readonly LogRow[] }) {
  return (
    <section className="p-card p-panel">
      <h3>상태 전이 로그 <small>/state_event · 최신 순</small></h3>
      <ul className="p-rows p-log">
        {rows.length === 0 && <li>아직 기록 없음</li>}
        {rows.map((row, i) => (
          // 같은 시각에 같은 코드가 올 수 있어 뒤에서부터 센 번호를 함께 씁니다.
          <li key={`${rows.length - i}-${row.code}`}><time>{row.time}</time><span>{row.text}</span><code>{row.code}</code></li>
        ))}
      </ul>
    </section>
  );
}

/** 본문 아래에 펼쳐지는 진단 패널. 타임라인과 동기화 패널은 전체 너비, 나머지는 두 열을 따로 쌓습니다. */
export function EngineerPanels({ top }: { readonly top?: ReactNode }) {
  const { store } = useProcessServices();
  const { process, history } = useStore(store.snapshot);
  return (
    <aside className="process p-engineer" aria-label="엔지니어 패널">
      {top}
      <TimelinePanel />
      <TwinPanel />
      <div>
        <LiveMetrics />
        <PriorityPanel active={activeRule(process)} />
      </div>
      <div>
        <LiveReception />
        <EventLogPanel rows={logRows(history, process.startedAt)} />
      </div>
    </aside>
  );
}
