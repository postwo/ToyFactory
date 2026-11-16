import { formatClock } from '../../../shared/lib/math';
import type { Tone } from '../../../shared/ui/tone';
import type { CameraZone } from '../domain/manualControl';
import { STATES, VOICE, priorityOf, voiceTone, type StateCode } from '../domain/vocabulary';
import type { AutoSimulation } from '../simulation/AutoSimulation';
import type { SimContext } from '../simulation/SimContext';
import { DETECTION_KINDS, ZONE_ANCHORS, type DetectionKind } from './catalog';
import type { InstrumentPanel, InstrumentValues } from './Instrument';
import type { TopicMonitor } from './TopicMonitor';
import type { DetectionView, GestureView, LiveSnapshot, Mode, ModePanel, PlanScene, StatusView, VoiceView } from './types';

export interface GestureInput {
  readonly name: string;
  readonly code: string;
  readonly action: string;
  readonly confidence: number;
  readonly votes: number;
  readonly tone: Tone;
  readonly zone: CameraZone | null;
  readonly offsetX?: number;
}

/**
 * 시뮬레이션 상태를 화면용 스냅샷·장면으로 바꾸는 표현 모델의 기반 클래스.
 * 음성, 이벤트, 토픽, 우선순위처럼 모드와 무관한 부분은 여기서 만들고
 * 모드마다 다른 부분은 하위 클래스(AutoPresenter, ManualPresenter)가 채웁니다.
 */
export abstract class LivePresenter {
  abstract readonly mode: Mode;

  protected constructor(
    protected readonly ctx: SimContext,
    protected readonly auto: AutoSimulation,
    private readonly instruments: InstrumentPanel,
    private readonly topics: TopicMonitor,
  ) {}

  present(paused: boolean): LiveSnapshot {
    const status = this.status(this.currentState());
    return {
      mode: this.mode,
      paused,
      status,
      destination: this.destination(),
      cycles: this.auto.cycles,
      clock: this.ctx.clock,
      position: this.positionText(),
      voice: this.voice(),
      gesture: this.gesture(),
      instruments: this.instruments.read(this.instrumentValues()),
      detections: this.detections(),
      events: this.ctx.log.events,
      topics: this.topics.read(this.ctx.time),
      priority: priorityOf(status.state),
      panel: this.panel(status),
    };
  }

  abstract planScene(): PlanScene;

  protected abstract currentState(): StateCode;
  protected abstract destination(): string;
  protected abstract positionText(): string;
  protected abstract gesture(): GestureView;
  protected abstract instrumentValues(): InstrumentValues;
  protected abstract detections(): DetectionView[];
  protected abstract panel(status: StatusView): ModePanel;

  protected status(state: StateCode): StatusView {
    const info = STATES[state];
    return { state, tone: info.tone, title: info.label, detail: `${state} · ${this.causeText()}` };
  }

  protected abstract causeText(): string;

  /** 작업대(로봇팔·선반·하역 구역)는 어느 모드든 자동 시뮬레이션 상태를 그대로 씁니다. */
  protected workcell(): Pick<PlanScene, 'arm' | 'shelf' | 'pallet'> {
    return { arm: this.auto.armPose(), shelf: this.auto.shelf, pallet: this.auto.pallet };
  }

  protected webcamFps(): number {
    return 28.6 + Math.sin(this.ctx.time) * 0.8;
  }

  protected gestureView(input: GestureInput): GestureView {
    const anchor = input.zone ? ZONE_ANCHORS[input.zone] : null;
    return {
      name: input.name, code: input.code, action: input.action, confidence: input.confidence,
      votes: input.votes, tone: input.tone, zone: input.zone,
      hand: anchor ? [anchor[0] + (input.offsetX ?? 0), anchor[1]] : null,
    };
  }

  protected detection(kind: DetectionKind, distance: number, confidence: number, inPath: boolean): DetectionView {
    const info = DETECTION_KINDS[kind];
    return { label: info.label, className: info.className, tone: info.tone, distance, confidence, inPath };
  }

  private voice(): VoiceView {
    const code = this.ctx.log.voice;
    if (!code) return { active: false, text: '음성 안내 없음', meta: '/voice_event · 같은 안내는 5초 안에 반복하지 않음', tone: null };
    return { active: true, text: VOICE[code], meta: `${code} · ${formatClock(this.ctx.log.voiceAt)}`, tone: voiceTone(code) };
  }
}

