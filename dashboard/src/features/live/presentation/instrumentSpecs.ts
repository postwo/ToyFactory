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
