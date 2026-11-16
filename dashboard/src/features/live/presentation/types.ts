import type { Vec2 } from '../../../shared/lib/math';
import type { Tone } from '../../../shared/ui/tone';
import type { ArmPose, JointSolution } from '../domain/RobotArm';
import type { CameraZone, ManualCommand } from '../domain/manualControl';
import type { PriorityKey, StateCode } from '../domain/vocabulary';
import type { StateEvent } from '../simulation/EventLog';
import type { InstrumentReading } from './Instrument';

export type Mode = 'AUTO' | 'MANUAL';

/* ───── DOM 용 스냅샷 (10 Hz) ───── */

export interface StatusView {
  readonly state: StateCode;
  readonly tone: Tone;
  readonly title: string;
  readonly detail: string;
}

export interface VoiceView {
  readonly active: boolean;
  readonly text: string;
  readonly meta: string;
  readonly tone: Tone | null;
}

export interface GestureView {
  readonly name: string;
  readonly code: string;
  readonly action: string;
  readonly confidence: number;
  readonly votes: number;
  readonly tone: Tone;
  readonly zone: CameraZone | null;
  /** 웹캠 칸 안의 손 위치(%) */
  readonly hand: Vec2 | null;
}

export interface DetectionView {
  readonly label: string;
  readonly className: string;
  readonly tone: Tone;
  readonly distance: number;
  readonly confidence: number;
  readonly inPath: boolean;
}

export interface TopicReading {
  readonly name: string;
  readonly description: string;
  readonly age: number;
  readonly limit: number;
  readonly ratio: number;
  readonly tone: Tone;
  readonly label: string;
}

export interface FlowStepView {
  readonly title: string;
  readonly subtitle: string;
  readonly byHuman: boolean;
  readonly status: 'done' | 'now' | 'todo';
  /** 지금 단계의 진행률(%) */
  readonly progress: number;
}

export type ArmStatus = 'IDLE' | 'BUSY' | 'DONE' | 'FAILED';

export interface ArmView {
  readonly status: ArmStatus;
  readonly tone: Tone;
  readonly step: string;
  readonly slot: string;
  readonly joints: { readonly yaw: string; readonly shoulder: string; readonly elbow: string; readonly grip: string };
}

export interface CommandMapItemView {
  readonly label: string;
  readonly gestureCode: string;
  readonly command: string;
  readonly detail: string;
  readonly active: boolean;
}

export interface PadView {
  readonly tone: Tone;
  readonly commandLabel: string;
  readonly commandCode: string;
  readonly holdAge: number;
  readonly holdRatio: number;
  readonly reaction: string;
  readonly linear: number;
  readonly angular: number;
  readonly activeRow: ManualCommand | null;
}

export type ModePanel =
  | { readonly kind: 'auto'; readonly flow: readonly FlowStepView[]; readonly arm: ArmView }
  | { readonly kind: 'manual'; readonly tone: Tone; readonly commands: readonly CommandMapItemView[]; readonly pad: PadView };

export interface LiveSnapshot {
  readonly mode: Mode;
  readonly paused: boolean;
  readonly status: StatusView;
  readonly destination: string;
  readonly cycles: number;
  readonly clock: string;
  readonly position: string;
  readonly voice: VoiceView;
  readonly gesture: GestureView;
  readonly instruments: readonly InstrumentReading[];
  readonly detections: readonly DetectionView[];
  readonly events: readonly StateEvent[];
  readonly topics: readonly TopicReading[];
  readonly priority: PriorityKey | null;
  readonly panel: ModePanel;
}

/* ───── 캔버스 용 장면 (매 프레임) ───── */

export interface TrailView {
  readonly points: readonly Vec2[];
  readonly tone: Tone;
  readonly opacity: number;
  /** 선 두께: 미터, 최소 픽셀 */
  readonly width: number;
  readonly minWidth: number;
}

export interface PlanScene {
  readonly arm: ArmPose;
  readonly shelf: readonly number[];
  readonly pallet: number;
  readonly robot: { readonly at: Vec2; readonly heading: number; readonly tone: Tone; readonly cargo: boolean };
  readonly trail: TrailView | null;
  readonly cone: { readonly alert: boolean } | null;
  readonly manualArea: boolean;
  readonly person: { readonly at: Vec2; readonly heading: number; readonly distance: number } | null;
  readonly worker: Vec2 | null;
  readonly stopSign: boolean;
}

export interface ArmScene {
  readonly pose: ArmPose;
  readonly joints: JointSolution;
  readonly shelf: readonly number[];
  readonly slot: number;
  readonly cargo: boolean;
  readonly docked: boolean;
  readonly lowerGuide: boolean;
}

export interface DialScene {
  readonly linear: number;
  readonly angular: number;
}
