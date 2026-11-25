import type { Vec2 } from '../../../shared/lib/math';

/**
 * Unity SampleScene 의 작업 셀 배치(m). 씬의 월드 좌표를 위에서 본 값으로, x 는 오른쪽, z 는 화면 위쪽입니다.
 * 씬에서 옮겨 적은 값이라 씬 배치를 바꾸면 여기도 함께 고쳐야 합니다.
 */
export interface Area {
  /** 중심 */
  readonly x: number;
  readonly z: number;
  /** x 방향 길이 */
  readonly width: number;
  /** z 방향 길이 */
  readonly depth: number;
}

export interface LabeledArea extends Area {
  readonly label: string;
}

export interface WorkcellLayout {
  /** 평면도에 담는 범위 */
  readonly bounds: { readonly minX: number; readonly maxX: number; readonly minZ: number; readonly maxZ: number };
  readonly tables: readonly Area[];
  readonly robotStand: Area;
  /** LIMO 주행 라인 */
  readonly lines: readonly Area[];
  readonly places: readonly LabeledArea[];
  /** FR5 초기 자세를 위에서 본 관절 위치 [x, z]. 첫 점이 베이스 */
  readonly armInitial: readonly Vec2[];
  readonly limo: {
    readonly length: number;
    readonly width: number;
    readonly initial: { readonly x: number; readonly z: number; readonly unityYawDeg: number };
  };
}

const area = (x: number, z: number, width: number, depth: number): Area => ({ x, z, width, depth });

export const SAMPLE_SCENE_LAYOUT: WorkcellLayout = {
  bounds: { minX: -0.35, maxX: 2.25, minZ: -1.0, maxZ: 0.5 },
  /** 작업대 Table 1~5 */
  tables: [
    area(0.19, 0, 0.5, 0.8),
    area(1.609, 0, 0.5, 0.8),
    area(0.15, -0.651, 0.8, 0.5),
    area(0.951, -0.651, 0.8, 0.5),
    area(1.752, -0.651, 0.8, 0.5),
  ],
  robotStand: area(0.908, 0.029, 0.81, 0.6),
  // LeftLine, RightLine
  lines: [area(0.95, -0.821, 2.402, 0.01), area(0.95, -0.471, 2.402, 0.01)],
  places: [
    { label: '포장 위치', ...area(0.193, 0.0575, 0.3, 0.399) },
    { label: '키팅 위치', ...area(1.574, 0.0575, 0.3, 0.399) },
  ],
  armInitial: [[0.932, 0.029], [0.932, -0.396], [0.932, -0.791], [1.034, -0.791]],
  limo: { length: 0.32, width: 0.22, initial: { x: 1.3, z: -0.643, unityYawDeg: -90 } },
};
