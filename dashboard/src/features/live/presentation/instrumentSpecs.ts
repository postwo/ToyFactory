import { Format, type InstrumentSpec } from './Instrument';

const WEBCAM: Omit<InstrumentSpec, 'id'> = {
  label: '웹캠', unit: 'fps', criterion: '15 fps 미만이면 경고', min: 0, max: 35, warnBelow: 15, format: Format.fixed(1),
};

export const AUTO_INSTRUMENTS: readonly InstrumentSpec[] = [
  { id: 'v', label: '선속도', unit: 'm/s', criterion: '기본 0.30 · 수동 0.15', min: 0, max: 0.4, format: Format.fixed(2) },
  { id: 'w', label: '각속도', unit: 'rad/s', criterion: '곡선 구간에서 오름', min: -0.1, max: 0.5, format: Format.fixed(2) },
  { id: 'le', label: '라인 오차', unit: '', criterion: '-1 왼쪽 … +1 오른쪽', min: -0.3, max: 0.3, baseline: true, format: Format.signed(2) },
  { id: 'fr', label: '라인 실패율', unit: '%', criterion: '3초 미검출이면 LINE_LOST', min: 0, max: 30, format: Format.fixed(0) },
  { id: 'yl', label: 'YOLO 지연', unit: 'ms', criterion: '토픽 끊김 기준 1 s', min: 0, max: 120, format: Format.fixed(0) },
  { id: 'fps', ...WEBCAM },
];

export const MANUAL_INSTRUMENTS: readonly InstrumentSpec[] = [
  { id: 'mv', label: '선속도', unit: 'm/s', criterion: '전진 0.15 · 좌우 0.10', min: 0, max: 0.2, format: Format.fixed(2) },
  { id: 'mw', label: '각속도', unit: 'rad/s', criterion: '좌 +0.5 · 우 −0.5 · 회전 0.6', min: -0.7, max: 0.7, baseline: true, format: Format.signed(2) },
  { id: 'rt', label: '명령 반응', unit: 'ms', criterion: '90% 도달까지 · 기준 500 ms', min: 0, max: 600, warnAbove: 500, format: Format.fixed(0) },
  { id: 'age', label: '마지막 명령 후', unit: 's', criterion: '0.5 s 넘으면 정지', min: 0, max: 1, format: Format.fixed(2) },
  { id: 'mconf', label: '손동작 확률', unit: '', criterion: '0.70 이상 · 10프레임 중 7', min: 0, max: 1, format: Format.fixed(2) },
  { id: 'mfps', ...WEBCAM },
];
