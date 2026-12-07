/*
 * 디지털트윈 동기화(명세 3-3, 6장). Unity 가 /twin/metrics 로 2 Hz 로 보냅니다.
 * std_msgs/String 의 data 에 담긴 JSON 이고, 모르는 값은 0 이 아니라 null 입니다.
 *   {"latency_ms_max_2s": 60, "latency_mode": "absolute", "joint_err_moving_max_deg": 1.2,
 *    "joint_err_deg": [0.3, 1.2, 0.8, 0.1, 0.2, 0.0], "input_age_s": {"fr5_joint": 0.05, "gripper": 0.1, "limo": 0.04}}
 */

export const TWIN_LIMITS = {
  /** 이보다 크면 늦음 */
  latencyMs: 100,
  jointErrorDeg: 3,
  /** 관절 막대를 강조하기 시작하는 값 */
  jointWatchDeg: 2,
  /** Unity 입력이 이 시간(초)을 넘게 안 오면 멈춤 */
  inputStaleS: 1,
  /** /twin/metrics 자체가 이 시간(초)을 넘게 안 오면 멈춤 (2 Hz 의 세 번 분량) */
  metricsStaleS: 1.5,
} as const;

export const JOINT_COUNT = 6;

/** jitter: 두 PC 의 시계를 못 맞춰, 최근 최솟값과의 차이만 아는 상태 */
export type LatencyMode = 'absolute' | 'jitter';

export type TwinInput = 'fr5_joint' | 'gripper' | 'limo';

const INPUT_NAMES: Readonly<Record<TwinInput, string>> = { fr5_joint: 'FR5 관절', gripper: '그리퍼', limo: 'LIMO 위치' };

const INPUTS = Object.keys(INPUT_NAMES) as TwinInput[];

export interface TwinMetrics {
  readonly latencyMs: number | null;
  readonly latencyMode: LatencyMode;
  /** 팔이 움직이는 동안의 최대 오차. 움직이지 않았으면 null */
  readonly jointErrorMaxDeg: number | null;
  /** J1~J6 */
  readonly jointErrorsDeg: readonly (number | null)[];
  /** 입력별 마지막 수신 뒤 흐른 시간(초). 한 번도 안 왔으면 null */
  readonly inputAgeS: Readonly<Record<TwinInput, number | null>>;
}

type Fields = Readonly<Record<string, unknown>>;

const isObject = (value: unknown): value is Fields => typeof value === 'object' && value !== null && !Array.isArray(value);

const finiteOrNull = (value: unknown): number | null => (typeof value === 'number' && Number.isFinite(value) ? value : null);

function parseJson(text: string): Fields | null {
  try {
    const value: unknown = JSON.parse(text);
    return isObject(value) ? value : null;
  } catch {
    return null;
  }
}

/** 약속한 형식이 아니면 null */
export function parseTwinMetrics(message: unknown): TwinMetrics | null {
  if (!isObject(message) || typeof message.data !== 'string') return null;
  const body = parseJson(message.data);
  if (!body) return null;
  const { latency_mode: mode, input_age_s: ages, joint_err_deg: joints } = body;
  if ((mode !== 'absolute' && mode !== 'jitter') || !isObject(ages)) return null;
  const errors: readonly unknown[] = Array.isArray(joints) && joints.length === JOINT_COUNT ? joints : [];
  return {
    latencyMs: finiteOrNull(body.latency_ms_max_2s),
    latencyMode: mode,
    jointErrorMaxDeg: finiteOrNull(body.joint_err_moving_max_deg),
    jointErrorsDeg: Array.from({ length: JOINT_COUNT }, (_, i) => finiteOrNull(errors[i])),
    inputAgeS: {
      fr5_joint: finiteOrNull(ages.fr5_joint),
      gripper: finiteOrNull(ages.gripper),
      limo: finiteOrNull(ages.limo),
    },
  };
}

export type TwinState = 'waiting' | 'ok' | 'warn' | 'stale';

export interface TwinVerdict {
  readonly state: TwinState;
  readonly title: string;
  readonly detail: string;
}

export interface TwinSample {
  readonly metrics: TwinMetrics;
  /** 대시보드가 받은 시각(ms) */
  readonly receivedAt: number;
}

const verdict = (state: TwinState, title: string, detail: string): TwinVerdict => ({ state, title, detail });

const seconds = (ms: number): string => (ms / 1000).toFixed(2);

function staleInputs({ inputAgeS }: TwinMetrics): string | null {
  const stale = INPUTS.filter((input) => {
    const age = inputAgeS[input];
    return age === null || age > TWIN_LIMITS.inputStaleS;
  });
  if (!stale.length) return null;
  const names = stale.map((input) => INPUT_NAMES[input]).join('·');
  const ages = stale.map((input) => inputAgeS[input]);
  return ages.every((age) => age === null)
    ? `${names} 데이터가 아직 한 번도 안 들어왔어요`
    : `${names} 데이터가 ${Math.max(...ages.map((age) => age ?? 0)).toFixed(1)}초째 안 들어와요`;
}

/** 오차가 가장 큰 관절 이름. 값이 없으면 null */
function worstJoint(errors: readonly (number | null)[]): string | null {
  const known = errors.map((value) => value ?? -Infinity);
  const max = Math.max(...known);
  return Number.isFinite(max) ? `J${known.indexOf(max) + 1}` : null;
}

function delays(metrics: TwinMetrics): string[] {
  const { latencyMs, latencyMode, jointErrorMaxDeg, jointErrorsDeg } = metrics;
  const reasons: string[] = [];
  if (latencyMs !== null && latencyMs < 0) reasons.push('지연이 음수예요 · 두 PC 의 시계를 확인해 주세요');
  if (latencyMs !== null && latencyMs > TWIN_LIMITS.latencyMs) {
    reasons.push(`${latencyMode === 'absolute' ? '반영 지연' : '지연 흔들림'} ${Math.round(latencyMs)} ms`);
  }
  if (jointErrorMaxDeg !== null && jointErrorMaxDeg > TWIN_LIMITS.jointErrorDeg) {
    const joint = worstJoint(jointErrorsDeg);
    reasons.push(`관절 추종 오차 ${jointErrorMaxDeg.toFixed(1)}°${joint ? ` · ${joint}가 가장 많이 늦어요` : ''}`);
  }
  return reasons;
}

/** 위에서부터: 대기 → 멈춤 → 늦음 → 정상 */
export function judgeTwin(sample: TwinSample | null, now: number): TwinVerdict {
  if (!sample) return verdict('waiting', 'Unity 상태를 기다리는 중', '/twin/metrics 를 아직 받지 못했어요');
  const silentS = (now - sample.receivedAt) / 1000;
  if (silentS > TWIN_LIMITS.metricsStaleS) {
    return verdict('stale', 'Unity 상태를 받지 못해요', `/twin/metrics 가 ${silentS.toFixed(1)}초째 안 들어와요 (Unity·rosbridge 확인)`);
  }
  const { metrics } = sample;
  const stale = staleInputs(metrics);
  if (stale) return verdict('stale', 'Unity가 멈춰 있어요', stale);
  const reasons = delays(metrics);
  if (reasons.length) return verdict('warn', 'Unity가 조금 늦어요', reasons.join(' · '));
  // 지연을 모르는데 믿어도 된다고 하면 안 됩니다.
  if (metrics.latencyMs === null) return verdict('waiting', 'Unity 지연을 재는 중', '지연 값이 아직 없어요');
  return verdict('ok', 'Unity 화면을 믿어도 돼요', metrics.latencyMode === 'absolute'
    ? `PC 2에서 보낸 값이 약 ${seconds(metrics.latencyMs)}초 뒤에 반영돼요`
    : `지연 흔들림 ${Math.round(metrics.latencyMs)} ms · 시계를 맞추지 않아 실제 지연은 알 수 없어요`);
}
