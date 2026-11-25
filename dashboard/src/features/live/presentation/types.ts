import type { Tone } from '../../../shared/ui/tone';
import type { PriorityKey, StateCode } from '../domain/vocabulary';
import type { StateEvent } from '../simulation/EventLog';
import type { InstrumentReading } from './Instrument';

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

export interface LivePanel {
  readonly flow: readonly FlowStepView[];
}

export interface LiveSnapshot {
  readonly paused: boolean;
  readonly status: StatusView;
  readonly destination: string;
  readonly cycles: number;
  readonly clock: string;
  readonly position: string;
  readonly voice: VoiceView;
  readonly instruments: readonly InstrumentReading[];
  readonly detections: readonly DetectionView[];
  readonly events: readonly StateEvent[];
  readonly topics: readonly TopicReading[];
  readonly priority: PriorityKey | null;
  readonly panel: LivePanel;
}
