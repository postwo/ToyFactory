import type { Tone } from '../../../shared/ui/tone';

export interface FlowStep {
  readonly title: string;
  readonly subtitle: string;
  readonly byHuman: boolean;
}

/** 자동 반복 운반 다섯 단계 */
export const FLOW_STEPS: readonly FlowStep[] = [
  { title: '반복 시작', subtitle: '손 펴기 한 번', byHuman: true },
  { title: '로봇팔 적재', subtitle: '1번 창고 선반 → 적재함', byHuman: false },
  { title: '하역 장소로', subtitle: '라인 주행 PID', byHuman: false },
  { title: '하역', subtitle: '손 인식으로 감지', byHuman: true },
  { title: '창고 복귀', subtitle: '2초 뒤 출발', byHuman: false },
];

export type DetectionKind = 'PERSON' | 'STOP_SIGN';

export const DETECTION_KINDS: Readonly<Record<DetectionKind, { readonly label: string; readonly className: string; readonly tone: Tone }>> = {
  PERSON: { label: '사람', className: 'person', tone: 'alert' },
  STOP_SIGN: { label: '정지 표지판', className: 'stop sign', tone: 'wait' },
};
