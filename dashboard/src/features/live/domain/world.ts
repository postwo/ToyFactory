import type { Vec2 } from '../../../shared/lib/math';
import { Track } from './Track';

/** 작업장 크기(미터) */
export const WORLD = { width: 6.8, height: 3.5, cx: 3.75, cy: 1.75 } as const;

export const TRACK = new Track(WORLD.cx, WORLD.cy, 3.0, 0.95);

export const STATION_WAREHOUSE: Vec2 = TRACK.pointAt(0);
export const STATION_UNLOAD: Vec2 = TRACK.pointAt(0.5);
export const ARM_BASE: Vec2 = [0.66, WORLD.cy];
export const SHELF: Vec2 = [0.30, WORLD.cy];
export const PALLET: Vec2 = [STATION_UNLOAD[0] + 0.42, WORLD.cy];

/** 사람이 서 있는 P 지점과 표지판이 있는 S 지점(트랙 위치) */
export const PERSON_TRACK_S = 0.25;
export const SIGN_TRACK_S = 0.75;
export const PERSON_SPOT: Vec2 = [TRACK.pointAt(PERSON_TRACK_S)[0] + 0.12, TRACK.pointAt(PERSON_TRACK_S)[1]];
export const UNLOAD_WORKER: Vec2 = [PALLET[0] + 0.1, PALLET[1] + 0.55];

export interface Rect {
  readonly x0: number;
  readonly y0: number;
  readonly x1: number;
  readonly y1: number;
}

/** 수동 주행이 허용되는 트랙 안쪽 영역 */
export const MANUAL_AREA: Rect = { x0: 2.35, y0: 1.05, x1: 5.15, y1: 2.45 };
