/*
 * 도착한 시각들로 초당 장수를 셉니다. 화면에 띄우는 영상 토픽을 제한 없이 받아 셉니다.
 * 예전에는 작은 camera_info 를 셌는데, 큰 영상만 네트워크에서 막혀도 camera_info 는 계속 와서 정상으로 보였습니다.
 */

export const FRAME_RATE = {
  /** 이 시간(ms) 안에 온 것으로 계산 */
  windowMs: 2000,
  /** 이 시간(ms) 넘게 안 오면 끊김 */
  staleMs: 1500,
  /** 보내는 쪽의 설정 fps. live_workbox.py --publish-hz 기본값 10 */
  nominalFps: 10,
  /**
   * 이보다 낮으면 경고. 설정값(10)과 같게 두면 재는 값이 9.9~10.1 을 오가며 경고·정상이 번갈아 나옵니다.
   * 설정의 80% 아래로 떨어졌을 때만 실제로 느려진 것으로 봅니다.
   */
  warnBelowFps: 8,
} as const;

/** waiting 받은 적 없음 · measuring 아직 셀 수 없음 · ok · low 기준 미만 · stopped 받다가 끊김 */
export type FrameRateState = 'waiting' | 'measuring' | 'ok' | 'low' | 'stopped';

export interface FrameRate {
  readonly state: FrameRateState;
  /** 셀 수 없으면 null */
  readonly fps: number | null;
}

/** times 는 오래된 순서의 도착 시각(ms) */
export function frameRate(times: readonly number[], now: number): FrameRate {
  const last = times[times.length - 1];
  if (last === undefined) return { state: 'waiting', fps: null };
  if (now - last > FRAME_RATE.staleMs) return { state: 'stopped', fps: 0 };
  const recent = times.filter((time) => now - time <= FRAME_RATE.windowMs);
  const span = last - recent[0]!;
  if (recent.length < 2 || span <= 0) return { state: 'measuring', fps: null };
  // 장수가 아니라 간격의 수를 시간으로 나눠야 창의 가장자리에서 흔들리지 않습니다.
  const fps = ((recent.length - 1) * 1000) / span;
  return { state: fps < FRAME_RATE.warnBelowFps ? 'low' : 'ok', fps };
}
