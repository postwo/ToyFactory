import { useStore } from '../../../shared/hooks/useStore';
import { TWIN_LIMITS, type TwinState } from '../domain/twin';
import { TREND_WINDOW_MS, type TrendPoint, type TwinSnapshot } from '../service/TwinMonitor';
import { useProcessServices } from './ProcessContext';
import './process.css';

const VERDICT_ICON: Readonly<Record<TwinState, string>> = { waiting: '…', ok: '✅', warn: '⚠️', stale: '⛔' };

/** 이보다 오래 비면 선을 잇지 않습니다. 끊긴 구간이 이어진 것처럼 보이면 안 됩니다. */
const GAP_MS = TWIN_LIMITS.metricsStaleS * 1000;

const CHART = { width: 100, height: 30 } as const;

/** 시간 축 위의 선 조각들. 값이 없거나 오래 빈 곳에서 나눕니다. 기준선이 가운데에 옵니다. */
export function trendSegments(points: readonly TrendPoint[], now: number, limit: number): string[] {
  const segments: string[][] = [];
  let previous: number | null = null;
  points.forEach(({ time, value }) => {
    if (value === null) {
      previous = null;
      return;
    }
    if (previous === null || time - previous > GAP_MS) segments.push([]);
    const x = CHART.width * (1 - (now - time) / TREND_WINDOW_MS);
    const y = CHART.height * (1 - Math.min(Math.max(value / (limit * 2), 0), 1));
    segments[segments.length - 1]!.push(`${x.toFixed(1)},${y.toFixed(1)}`);
    previous = time;
  });
  // 점 하나짜리 조각도 보이게 같은 점을 한 번 더 씁니다.
  return segments.map((segment) => (segment.length === 1 ? [...segment, ...segment] : segment).join(' '));
}

interface TrendProps {
  readonly label: string;
  readonly value: number | null;
  readonly digits: number;
  readonly unit: string;
  readonly limit: number;
  readonly points: readonly TrendPoint[];
  readonly now: number;
}

function Trend({ label, value, digits, unit, limit, points, now }: TrendProps) {
  return (
    <div className="p-trend">
      <p>
        <span>{label}</span>
        <b className={value !== null && value > limit ? 'over' : undefined}>{value === null ? '—' : `${value.toFixed(digits)} ${unit}`}</b>
        <small>기준 {limit} {unit}</small>
      </p>
      <svg viewBox={`0 0 ${CHART.width} ${CHART.height}`} preserveAspectRatio="none" role="img" aria-label={`${label} 최근 1분 추이`}>
        <line x1="0" x2={CHART.width} y1={CHART.height / 2} y2={CHART.height / 2} />
        {trendSegments(points, now, limit).map((segment) => <polyline key={segment} points={segment} />)}
      </svg>
      <small className="p-axis"><span>1분 전</span><span>점선 = 기준</span><span>지금</span></small>
    </div>
  );
}

export function TwinView({ now, sample, verdict, latency, jointError }: TwinSnapshot) {
  // 끊긴 뒤의 마지막 값은 지금 값처럼 보이므로 숫자와 막대를 비웁니다.
  const live = sample && now - sample.receivedAt <= GAP_MS ? sample.metrics : null;
  const jitter = sample?.metrics.latencyMode === 'jitter';
  return (
    <section className="p-card p-panel p-twin">
      <h3>디지털트윈 동기화 <small>/twin/metrics</small></h3>
      <div className={`p-verdict is-${verdict.state}`} role="status">
        <i aria-hidden="true">{VERDICT_ICON[verdict.state]}</i>
        <div><b>{verdict.title}</b><span>{verdict.detail}</span></div>
      </div>
      <div className="p-twin-body">
        <div>
          <Trend
            label={jitter ? '지연 흔들림 (실기→Unity)' : '반영 지연 (실기→Unity)'} unit="ms" digits={0}
            value={live?.latencyMs ?? null} limit={TWIN_LIMITS.latencyMs} points={latency} now={now}
          />
          <Trend
            label="관절 추종 오차 (이동 중 최대)" unit="°" digits={1}
            value={live?.jointErrorMaxDeg ?? null} limit={TWIN_LIMITS.jointErrorDeg} points={jointError} now={now}
          />
        </div>
        <div>
          <h4>관절별 추종 오차 <small>막대 끝 = 기준 {TWIN_LIMITS.jointErrorDeg.toFixed(1)}°</small></h4>
          <ul className="p-joints">
            {Array.from({ length: 6 }, (_, i) => {
              const error = live?.jointErrorsDeg[i] ?? null;
              const width = error === null ? 0 : Math.min(error / TWIN_LIMITS.jointErrorDeg, 1) * 100;
              return (
                <li key={i} className={error !== null && error >= TWIN_LIMITS.jointWatchDeg ? 'watch' : undefined}>
                  <code>J{i + 1}</code>
                  <i><i style={{ width: `${width}%` }} /></i>
                  <b>{error === null ? '—' : `${error.toFixed(1)}°`}</b>
                </li>
              );
            })}
          </ul>
        </div>
      </div>
    </section>
  );
}

export function TwinPanel() {
  const { twin } = useProcessServices();
  return <TwinView {...useStore(twin.snapshot)} />;
}
