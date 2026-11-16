import type { Vec2 } from '../../../shared/lib/math';
import type { Tone } from '../../../shared/ui/tone';
import type { CameraZone, ManualCommand } from '../domain/manualControl';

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

export interface CommandMapEntry {
  readonly label: string;
  readonly gestureCode: string;
  readonly command: ManualCommand | 'MODE_SWITCH';
  readonly detail: string;
}

/** 수동 모드 상단의 손동작별 명령 지도 */
export const COMMAND_MAP: readonly CommandMapEntry[] = [
  { label: '엄지 척', gestureCode: 'THUMB_UP', command: 'FORWARD', detail: '0.15 m/s' },
  { label: '검지 왼쪽', gestureCode: 'POINT_SIDE', command: 'TURN_LEFT', detail: '0.10 · +0.5' },
  { label: '검지 오른쪽', gestureCode: 'POINT_SIDE', command: 'TURN_RIGHT', detail: '0.10 · −0.5' },
  { label: '샤카', gestureCode: 'SHAKA', command: 'SPIN', detail: '0 · +0.6 rad/s' },
  { label: '손 내림·주먹', gestureCode: 'NONE·CLOSED', command: 'STOP', detail: '즉시 0' },
  { label: 'OK 사인 2초', gestureCode: 'OK_SIGN', command: 'MODE_SWITCH', detail: '자동으로' },
];

/** 수동 조종 속도표: 속도 값은 COMMANDS 에서 가져옵니다. */
export const SPEED_TABLE: ReadonlyArray<{ readonly label: string; readonly command: ManualCommand }> = [
  { label: '엄지 척', command: 'FORWARD' },
  { label: '검지 왼쪽', command: 'TURN_LEFT' },
  { label: '검지 오른쪽', command: 'TURN_RIGHT' },
  { label: '샤카', command: 'SPIN' },
  { label: '손 내림·주먹', command: 'STOP' },
];

export const MANUAL_RULES: readonly string[] = [
  '손동작을 유지하는 동안만 움직이고, 손을 내리면 바로 멈춥니다.',
  '사람이 감지되면 엄지 척을 유지해도 멈춥니다 (우선순위 2).',
  '방향은 분류기가 아니라 검지 뿌리→끝 좌표로 정합니다. 애매하면 멈춥니다.',
];

export type DetectionKind = 'PERSON' | 'STOP_SIGN';

export const DETECTION_KINDS: Readonly<Record<DetectionKind, { readonly label: string; readonly className: string; readonly tone: Tone }>> = {
  PERSON: { label: '사람', className: 'person', tone: 'alert' },
  STOP_SIGN: { label: '정지 표지판', className: 'stop sign', tone: 'wait' },
};

/** 웹캠 칸 안에서 각 구역의 손 표시 위치(%) */
export const ZONE_ANCHORS: Readonly<Record<CameraZone, Vec2>> = {
  cmd: [50, 28],
  limo: [26, 76],
  unload: [74, 76],
};

export const CAMERA_ZONES: ReadonlyArray<{ readonly id: CameraZone; readonly label: string }> = [
  { id: 'cmd', label: '명령 구역' },
  { id: 'limo', label: 'LIMO' },
  { id: 'unload', label: '하역' },
];
