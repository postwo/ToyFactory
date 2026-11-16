import { distance, ease, type Vec2 } from '../../../shared/lib/math';
import { RobotArm, type ArmPose, type ArmProgram } from '../domain/RobotArm';
import type { StateCode, VoiceCode } from '../domain/vocabulary';
import { PERSON_SPOT, TRACK } from '../domain/world';
import type { SimContext, Simulation } from './SimContext';

export type PhaseKey = 'IDLE' | 'LOAD' | 'LOADFAIL' | 'EMPTY' | 'GO1' | 'PSTOP' | 'GO2' | 'UNLOAD' | 'GO3' | 'SIGN' | 'GO4';

/** 0 = 없음, 1 = 1 창고, 2 = 2 하역 */
export type Destination = 0 | 1 | 2;

export interface Phase {
  readonly state: StateCode;
  readonly duration: number;
  /** 트랙 위치 s 시작·끝 */
  readonly from: number;
  readonly to: number;
  readonly destination: Destination;
  readonly arm?: ArmProgram;
  readonly person?: boolean;
  readonly sign?: boolean;
  readonly unload?: boolean;
}

/** 시연 타임라인: S1 반복 운반 + S3 사람 감지 + S5 표지판 + S13 빈 선반 */
const PHASES: Readonly<Record<PhaseKey, Phase>> = {
  IDLE: { state: 'IDLE', duration: 2.5, from: 0, to: 0, destination: 0 },
  LOAD: { state: 'LOADING', duration: 7, from: 0, to: 0, destination: 1, arm: 'load' },
  LOADFAIL: { state: 'LOADING', duration: 4, from: 0, to: 0, destination: 1, arm: 'fail' },
  EMPTY: { state: 'IDLE', duration: 5, from: 0, to: 0, destination: 0 },
  GO1: { state: 'FOLLOWING', duration: 4, from: 0, to: 0.2, destination: 2, person: true },
  PSTOP: { state: 'STOPPED_BY_PERSON', duration: 3.5, from: 0.2, to: 0.2, destination: 2, person: true },
  GO2: { state: 'FOLLOWING', duration: 5, from: 0.2, to: 0.5, destination: 2 },
  UNLOAD: { state: 'UNLOAD_WAIT', duration: 5, from: 0.5, to: 0.5, destination: 2, unload: true },
  GO3: { state: 'FOLLOWING', duration: 4, from: 0.5, to: 0.72, destination: 1, sign: true },
  SIGN: { state: 'STOP_SIGN_WAIT', duration: 3, from: 0.72, to: 0.72, destination: 1, sign: true },
  GO4: { state: 'FOLLOWING', duration: 5, from: 0.72, to: 1, destination: 1 },
};

interface Transition {
  readonly next: PhaseKey;
  readonly cause: string;
  readonly voice?: VoiceCode;
  readonly note?: string;
}

/** 자동 모드 반복 운반 시뮬레이션 */
export class AutoSimulation implements Simulation {
  static readonly UNLOAD_AT = 0.62;
  static readonly PERSON_VISIBLE_FROM = 0.1;
  static readonly SHELF_SIZE = 3;

  private key: PhaseKey = 'IDLE';
  private elapsed = 0;
  private picked = false;
  private released = false;
  private unloaded = false;
  private slots: number[] = this.fullShelf();
  private currentSlot = 0;
  private cycleCount = 0;
  private lastCause = 'BOOT';
  private carrying = false;
  private palletCount = 0;

  constructor(private readonly ctx: SimContext, private readonly arm: RobotArm) {}

  get phaseKey(): PhaseKey { return this.key; }
  get phase(): Phase { return PHASES[this.key]; }
  get phaseTime(): number { return this.elapsed; }
  get progress(): number { return Math.min(1, this.elapsed / this.phase.duration); }
  get state(): StateCode { return this.phase.state; }
  get cause(): string { return this.lastCause; }
  get cycles(): number { return this.cycleCount; }
  get cargo(): boolean { return this.carrying; }
  get pallet(): number { return this.palletCount; }
  get slot(): number { return this.currentSlot; }
  get shelf(): readonly number[] { return this.slots; }
  get nextBox(): number { return this.slots.indexOf(1); }
  get boxesLeft(): number { return this.slots.reduce((a, b) => a + b, 0); }
  get docked(): boolean { return this.key === 'IDLE' || this.key === 'LOAD' || this.key === 'LOADFAIL' || this.key === 'EMPTY'; }

  /** 트랙 위치 s (구간 안에서 살짝 가감속) */
  get position(): number {
    const { from, to } = this.phase, f = this.progress;
    return from + (to - from) * (from !== to ? ease(f) * 0.15 + f * 0.85 : 0);
  }

  get robotAt(): Vec2 { return TRACK.pointAt(this.position); }
  get heading(): number { return TRACK.headingAt(this.position); }

  get personVisible(): boolean {
    return !!this.phase.person && (this.key === 'PSTOP' || this.position >= AutoSimulation.PERSON_VISIBLE_FROM);
  }

  personDistance(): number {
    return Math.max(0.62, distance(PERSON_SPOT, this.robotAt) - 0.16);
  }

  armPose(): ArmPose {
    const program = this.phase.arm;
    return program ? this.arm.pose(program, this.progress, this.currentSlot) : this.arm.rest(this.nextBox < 0);
  }

  /** 모드 전환 등으로 처음부터 다시 시작 */
  reset(cause: string): void {
    this.enter('IDLE');
    this.lastCause = cause;
    this.carrying = false;
  }

  step(dt: number): void {
    this.elapsed += dt;
    const phase = this.phase, f = this.progress;
    if (phase.arm === 'load') {
      if (!this.picked && f >= RobotArm.GRASP_AT) {
        this.picked = true;
        this.slots[this.currentSlot] = 0;
      }
      if (!this.released && f >= RobotArm.PLACE_AT) {
        this.released = true;
        this.carrying = true;
      }
    }
    if (phase.unload && !this.unloaded && f >= AutoSimulation.UNLOAD_AT) {
      this.unloaded = true;
      this.carrying = false;
      this.palletCount += 1;
    }
    if (this.elapsed >= phase.duration) {
      const transition = this.transitionFrom(this.key);
      this.enter(transition.next);
      this.lastCause = transition.cause;
      this.ctx.log.record({
        time: this.ctx.time, from: phase.state, to: PHASES[transition.next].state,
        cause: transition.cause, voice: transition.voice, note: transition.note,
      });
    }
    this.ctx.log.expireVoice(this.ctx.time, this.key === 'PSTOP' || this.key === 'EMPTY');
  }

  private transitionFrom(key: PhaseKey): Transition {
    const toWarehouseLoad = (): PhaseKey => (this.nextBox >= 0 ? 'LOAD' : 'LOADFAIL');
    switch (key) {
      case 'IDLE': return { next: toWarehouseLoad(), cause: 'HAND_START' };
      case 'LOAD': return { next: 'GO1', cause: 'LOAD_DONE' };
      case 'LOADFAIL': return { next: 'EMPTY', cause: 'LOAD_FAILED', voice: 'LOAD_FAILED' };
      case 'EMPTY':
        this.slots = this.fullShelf();
        this.palletCount = 0;
        return { next: 'LOAD', cause: 'HAND_START', note: '선반 보충 후 명령 구역 손 펴기' };
      case 'GO1': return { next: 'PSTOP', cause: 'PERSON', voice: 'PERSON_STOP' };
      case 'PSTOP': return { next: 'GO2', cause: 'PERSON_CLEARED', voice: 'RESUME' };
      case 'GO2': return { next: 'UNLOAD', cause: 'ARRIVED_UNLOAD' };
      case 'UNLOAD': return { next: 'GO3', cause: 'UNLOADED' };
      case 'GO3': return { next: 'SIGN', cause: 'STOP_SIGN' };
      case 'SIGN': return { next: 'GO4', cause: 'SIGN_DONE' };
      case 'GO4':
        this.cycleCount += 1;
        return { next: toWarehouseLoad(), cause: 'ARRIVED_WAREHOUSE' };
    }
  }

  private enter(key: PhaseKey): void {
    this.key = key;
    this.elapsed = 0;
    this.picked = this.released = this.unloaded = false;
    if (key === 'LOAD') this.currentSlot = this.nextBox;
    if (key === 'LOADFAIL') this.currentSlot = 0;
  }

  private fullShelf(): number[] {
    return Array.from({ length: AutoSimulation.SHELF_SIZE }, () => 1);
  }
}
