/* 수동 모드 손동작 → /cmd_vel 명령 표 (S8 · S9 · S10) */

export type ManualCommand = 'NONE' | 'FORWARD' | 'TURN_LEFT' | 'TURN_RIGHT' | 'SPIN' | 'STOP';

export interface CommandSpec {
  readonly label: string;
  /** m/s */
  readonly linear: number;
  /** rad/s */
  readonly angular: number;
}

export const COMMANDS: Readonly<Record<ManualCommand, CommandSpec>> = {
  NONE: { label: '정지', linear: 0, angular: 0 },
  FORWARD: { label: '전진', linear: 0.15, angular: 0 },
  TURN_LEFT: { label: '좌회전', linear: 0.10, angular: 0.5 },
  TURN_RIGHT: { label: '우회전', linear: 0.10, angular: -0.5 },
  SPIN: { label: '제자리 회전', linear: 0, angular: 0.6 },
  STOP: { label: '정지', linear: 0, angular: 0 },
};

export const isMotion = (command: ManualCommand): boolean =>
  COMMANDS[command].linear !== 0 || COMMANDS[command].angular !== 0;

/** 웹캠 화면을 나눈 구역 */
export type CameraZone = 'cmd' | 'limo' | 'unload';

export type ManualGesture = 'NONE' | 'OK_SIGN' | 'THUMB_UP' | 'POINT_LEFT' | 'POINT_RIGHT' | 'SHAKA' | 'CLOSED';

export interface GestureSpec {
  readonly label: string;
  readonly code: string;
  readonly zone: CameraZone | null;
  /** 구역 안에서 손 위치를 옆으로 옮길 양(%) */
  readonly offsetX: number;
}

export const MANUAL_GESTURES: Readonly<Record<ManualGesture, GestureSpec>> = {
  NONE: { label: '손 없음', code: 'NONE', zone: null, offsetX: 0 },
  OK_SIGN: { label: 'OK 사인 2초', code: 'OK_SIGN', zone: 'cmd', offsetX: 0 },
  THUMB_UP: { label: '엄지 척', code: 'THUMB_UP', zone: 'cmd', offsetX: 0 },
  POINT_LEFT: { label: '검지 왼쪽', code: 'POINT_SIDE', zone: 'cmd', offsetX: -18 },
  POINT_RIGHT: { label: '검지 오른쪽', code: 'POINT_SIDE', zone: 'cmd', offsetX: 18 },
  SHAKA: { label: '샤카', code: 'SHAKA', zone: 'cmd', offsetX: 0 },
  CLOSED: { label: '주먹', code: 'CLOSED', zone: 'cmd', offsetX: 0 },
};

/** 손동작 인식 기준 */
export const RECOGNITION = { confidence: 0.70, window: 10, votes: 7 } as const;
