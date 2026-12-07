import { describe, expect, it } from 'vitest';
import { judgeTwin, parseTwinMetrics, type TwinMetrics } from './twin';

const BODY = {
  latency_ms_max_2s: 60, latency_mode: 'absolute', joint_err_moving_max_deg: 1.2,
  joint_err_deg: [0.3, 1.2, 0.8, 0.1, 0.2, 0], input_age_s: { fr5_joint: 0.05, gripper: 0.1, limo: 0.04 },
};

const message = (change: Record<string, unknown> = {}) => ({ data: JSON.stringify({ ...BODY, ...change }) });

const metrics = (change: Record<string, unknown> = {}): TwinMetrics => parseTwinMetrics(message(change))!;

const judge = (change: Record<string, unknown> = {}, afterMs = 0) =>
  judgeTwin({ metrics: metrics(change), receivedAt: 1000 }, 1000 + afterMs);

describe('parseTwinMetrics', () => {
  it('약속한 형식을 읽는다', () => {
    expect(metrics()).toEqual({
      latencyMs: 60, latencyMode: 'absolute', jointErrorMaxDeg: 1.2,
      jointErrorsDeg: [0.3, 1.2, 0.8, 0.1, 0.2, 0], inputAgeS: { fr5_joint: 0.05, gripper: 0.1, limo: 0.04 },
    });
  });

  it('모르는 값은 0 이 아니라 null', () => {
    const read = metrics({ latency_ms_max_2s: null, joint_err_deg: [1, 2], input_age_s: {} });

    expect(read.latencyMs).toBeNull();
    expect(read.jointErrorsDeg).toEqual([null, null, null, null, null, null]);
    expect(read.inputAgeS).toEqual({ fr5_joint: null, gripper: null, limo: null });
  });

  it.each([
    ['문자열이 아님', { data: 3 }],
    ['JSON 아님', { data: 'x' }],
    ['지연 방식 없음', message({ latency_mode: 'other' })],
    ['입력 경과 없음', message({ input_age_s: null })],
  ])('읽지 않는다: %s', (_name, input) => {
    expect(parseTwinMetrics(input)).toBeNull();
  });
});

describe('judgeTwin', () => {
  it('받은 적이 없으면 대기', () => {
    expect(judgeTwin(null, 0).state).toBe('waiting');
  });

  it('기준 안이면 정상이고 지연을 초로 알려 준다', () => {
    expect(judge()).toMatchObject({ state: 'ok', detail: expect.stringContaining('0.06초') });
  });

  it('기준값과 같으면 아직 정상', () => {
    const edge = { latency_ms_max_2s: 100, joint_err_moving_max_deg: 3, input_age_s: { fr5_joint: 1, gripper: 1, limo: 1 } };

    expect(judge(edge, 1500).state).toBe('ok');
  });

  it('시계를 못 맞춘 값은 실제 지연처럼 말하지 않는다', () => {
    expect(judge({ latency_mode: 'jitter' }).detail).toContain('실제 지연은 알 수 없어요');
  });

  it('지연이 기준을 넘으면 늦음', () => {
    expect(judge({ latency_ms_max_2s: 140 })).toMatchObject({ state: 'warn', detail: '반영 지연 140 ms' });
  });

  it('관절 오차가 넘으면 가장 늦은 관절을 알려 준다', () => {
    const result = judge({ joint_err_moving_max_deg: 3.4, joint_err_deg: [0, 3.4, 1, 0, 0, 0] });

    expect(result).toMatchObject({ state: 'warn', detail: expect.stringContaining('J2') });
  });

  it('음수 지연은 시계 문제로 알린다', () => {
    expect(judge({ latency_ms_max_2s: -30 })).toMatchObject({ state: 'warn', detail: expect.stringContaining('시계') });
  });

  it('입력이 끊기면 늦음보다 멈춤이 먼저', () => {
    const result = judge({ latency_ms_max_2s: 500, input_age_s: { fr5_joint: 3.2, gripper: 3.1, limo: 0.1 } });

    expect(result).toMatchObject({ state: 'stale', detail: 'FR5 관절·그리퍼 데이터가 3.2초째 안 들어와요' });
  });

  it('한 번도 안 온 입력도 멈춤', () => {
    const result = judge({ input_age_s: { fr5_joint: 0.1, gripper: 0.1, limo: null } });

    expect(result).toMatchObject({ state: 'stale', detail: 'LIMO 위치 데이터가 아직 한 번도 안 들어왔어요' });
  });

  it('/twin/metrics 자체가 끊기면 마지막 값이 좋아도 멈춤', () => {
    expect(judge({}, 1600).state).toBe('stale');
  });

  it('지연을 모르면 믿어도 된다고 하지 않는다', () => {
    expect(judge({ latency_ms_max_2s: null }).state).toBe('waiting');
  });
});
