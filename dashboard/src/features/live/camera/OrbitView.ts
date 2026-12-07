import type { UnityCameraConfig } from '../../../config/env';
import { clamp } from '../../../shared/lib/math';

/** Unity 씬에 놓인 초기 시점에서 얼마나 벗어났는지. 모두 0 이면 초기 시점입니다. */
export interface OrbitView {
  readonly yawDeg: number;
  readonly pitchDeg: number;
  /** 1 늘 때마다 바라보는 곳까지의 거리가 절반이 됩니다. */
  readonly zoom: number;
  readonly panRightM: number;
  readonly panUpM: number;
}

export type OrbitSettings = Pick<
  UnityCameraConfig,
  'degPerPixel' | 'panMPerPixel' | 'zoomStep' | 'pitchMinDeg' | 'pitchMaxDeg' | 'zoomLimit' | 'panLimitM'
>;

export const HOME_VIEW: OrbitView = { yawDeg: 0, pitchDeg: 0, zoom: 0, panRightM: 0, panUpM: 0 };

/** 끄는 방향으로 장면이 따라오도록 카메라를 돌립니다. */
export function rotate(view: OrbitView, dx: number, dy: number, settings: OrbitSettings): OrbitView {
  const yaw = view.yawDeg + dx * settings.degPerPixel;
  return {
    ...view,
    yawDeg: ((((yaw + 180) % 360) + 360) % 360) - 180,
    pitchDeg: clamp(view.pitchDeg + dy * settings.degPerPixel, settings.pitchMinDeg, settings.pitchMaxDeg),
  };
}

export function pan(view: OrbitView, dx: number, dy: number, settings: OrbitSettings): OrbitView {
  const limit = settings.panLimitM;
  return {
    ...view,
    panRightM: clamp(view.panRightM - dx * settings.panMPerPixel, -limit, limit),
    panUpM: clamp(view.panUpM + dy * settings.panMPerPixel, -limit, limit),
  };
}

/** wheelDeltaY 가 음수(휠을 위로)면 확대합니다. 장치마다 크기가 달라 방향만 씁니다. */
export function zoom(view: OrbitView, wheelDeltaY: number, settings: OrbitSettings): OrbitView {
  const limit = settings.zoomLimit;
  return { ...view, zoom: clamp(view.zoom - Math.sign(wheelDeltaY) * settings.zoomStep, -limit, limit) };
}

/** geometry_msgs/Twist 에 담는 약속. 받는 쪽은 Unity 의 OverviewCameraController 입니다. */
export function toTwist(view: OrbitView) {
  return {
    linear: { x: view.zoom, y: view.panRightM, z: view.panUpM },
    angular: { x: 0, y: view.pitchDeg, z: view.yawDeg },
  };
}
