/* 주행·인식 지표(명세 3-3): 라인 오차와 YOLO 지연. 로봇 메시지를 읽고 화면에 보일 값으로 바꿉니다. */

export const LINE_STALE_MS = 500;

/** 카메라 서버의 상태 신호는 1 Hz 라 세 번 분량을 기다립니다. */
export const HEALTH_STALE_MS = 3000;

export const LATENCY_WARN_MS = 1000;

/** waiting 받은 적 없음 · ok · warn · stopped 받다가 끊김 */
export type MetricState = 'waiting' | 'ok' | 'warn' | 'stopped';

export interface MetricReading {
  readonly state: MetricState;
  /** 믿을 수 있는 값이 없으면 null */
  readonly value: number | null;
  readonly hint: string;
}

/** limo_msgs/LineError */
export interface LineSample {
  readonly found: boolean;
  /** -1(왼쪽 끝) ~ 1(오른쪽 끝) */
  readonly error: number;
  /** 최근 1초에 선을 못 찾은 비율(0~1). 없으면 null */
  readonly failRatio: number | null;
}

/** glr_interfaces/Health 중 화면에 쓰는 값 */
export interface HealthSample {
  readonly rateHz: number;
  readonly latencyMs: number;
  /** 가짜 데이터로 도는 중 */
  readonly mock: boolean;
}

type Fields = Readonly<Record<string, unknown>>;

const fields = (message: unknown): Fields => (typeof message === 'object' && message !== null ? (message as Fields) : {});

const finite = (value: unknown): value is number => typeof value === 'number' && Number.isFinite(value);

export function parseLineError(message: unknown): LineSample | null {
  const { found, error, fail_ratio: ratio } = fields(message);
  if (typeof found !== 'boolean' || !finite(error)) return null;
  return { found, error, failRatio: finite(ratio) ? ratio : null };
}

export function parseHealth(message: unknown): HealthSample | null {
  const { rate_hz: rateHz, latency_ms: latencyMs, mock } = fields(message);
  if (!finite(rateHz) || !finite(latencyMs)) return null;
  return { rateHz, latencyMs, mock: mock === true };
}

const WAITING: MetricReading = { state: 'waiting', value: null, hint: '아직 받지 못함' };

// 끊긴 뒤의 마지막 값은 지금 값처럼 보이므로 비웁니다.
const STOPPED: MetricReading = { state: 'stopped', value: null, hint: '끊김' };

export function lineReading(sample: LineSample | null, ageMs: number): MetricReading {
  if (!sample) return WAITING;
  if (ageMs > LINE_STALE_MS) return STOPPED;
  const failed = sample.failRatio === null ? '' : ` · 최근 1초 실패 ${Math.round(sample.failRatio * 100)}%`;
  // 못 찾았을 때의 error 는 0 이라, 그대로 보이면 정중앙처럼 보입니다.
  if (!sample.found) return { state: 'warn', value: null, hint: `선을 못 찾음${failed}` };
  return { state: 'ok', value: sample.error, hint: `-1 왼쪽 … +1 오른쪽${failed}` };
}

export function latencyReading(sample: HealthSample | null, ageMs: number): MetricReading {
  if (!sample) return WAITING;
  if (ageMs > HEALTH_STALE_MS) return STOPPED;
  // 인식이 멈추면 카메라 서버가 지연을 0 으로 보냅니다.
  if (sample.rateHz <= 0) return { state: 'warn', value: null, hint: '인식이 멈춰 있음' };
  const mock = sample.mock ? '가짜 데이터 · ' : '';
  const slow = sample.latencyMs > LATENCY_WARN_MS;
  return {
    state: slow ? 'warn' : 'ok',
    value: sample.latencyMs,
    hint: `${mock}${slow ? '경고 · ' : ''}기준 ${LATENCY_WARN_MS} ms · ${sample.rateHz.toFixed(1)} 회/초`,
  };
}
