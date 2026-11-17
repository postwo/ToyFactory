import { clamp, distance, type Vec2 } from '../../../shared/lib/math';
import { COMMANDS, isMotion, type ManualCommand, type ManualGesture } from '../domain/manualControl';
import type { StateCode, VoiceCode } from '../domain/vocabulary';
import { MANUAL_AREA } from '../domain/world';
import type { SimContext, Simulation } from './SimContext';

interface ScriptEvent {
  readonly from: StateCode;
  readonly to: StateCode;
  readonly cause: string;
  readonly voice?: VoiceCode;
}

export interface ScriptStep {
  readonly gesture: ManualGesture;
  readonly duration: number;
  readonly command: ManualCommand;
  readonly state: StateCode;
  readonly event?: ScriptEvent;
  readonly spawnPerson?: boolean;
  readonly clearPerson?: boolean;
}

const step = (gesture: ManualGesture, duration: number, command: ManualCommand, state: StateCode = 'MANUAL', extra: Partial<ScriptStep> = {}): ScriptStep =>
  ({ gesture, duration, command, state, ...extra });

/** 시연 대본: 모드 전환 → 전진·좌·우·회전 → 사람 감지 정지 → 주먹 정지 */
const SCRIPT: readonly ScriptStep[] = [
  step('OK_SIGN', 2.0, 'NONE', 'IDLE'),
  step('NONE', 1.0, 'NONE', 'MANUAL', { event: { from: 'IDLE', to: 'MANUAL', cause: 'MODE_SWITCH', voice: 'MODE_MANUAL' } }),
  step('THUMB_UP', 3, 'FORWARD'),
  step('NONE', 1, 'NONE'),
  step('POINT_LEFT', 3, 'TURN_LEFT'),
  step('NONE', 1, 'NONE'),
  step('POINT_RIGHT', 3, 'TURN_RIGHT'),
  step('NONE', 1, 'NONE'),
  step('SHAKA', 3, 'SPIN'),
  step('NONE', 1, 'NONE'),
  step('THUMB_UP', 2, 'FORWARD', 'MANUAL', { spawnPerson: true }),
  step('THUMB_UP', 3, 'FORWARD', 'STOPPED_BY_PERSON', { event: { from: 'MANUAL', to: 'STOPPED_BY_PERSON', cause: 'PERSON', voice: 'PERSON_STOP' } }),
  step('THUMB_UP', 2, 'FORWARD', 'MANUAL', { clearPerson: true, event: { from: 'STOPPED_BY_PERSON', to: 'MANUAL', cause: 'PERSON_CLEARED', voice: 'RESUME' } }),
  step('NONE', 1.5, 'NONE'),
  step('CLOSED', 1.5, 'STOP'),
];
/** 대본 끝에서 돌아갈 위치(모드 전환 직후) */
const LOOP_FROM = 1;

export interface Obstacle {
  readonly at: Vec2;
  readonly heading: number;
}

/** 수동 모드: 손동작 대본을 따라 /cmd_vel 을 내고 1차 지연으로 속도를 따라갑니다. */
export class ManualSimulation implements Simulation {
  static readonly RESPONSE_TIME = 0.12;
  static readonly SAFETY_GAP = 0.5;
  static readonly PERSON_AHEAD = 1.1;
  static readonly PERSON_RADIUS = 0.2;
  static readonly WALL_MARGIN = 0.2;
  static readonly TRAIL_STEP = 0.02;
  static readonly TRAIL_LIMIT = 400;
  static readonly HOLD_LIMIT = 0.5;
  private static readonly START: Vec2 = [2.6, 1.95];

  private index = 0;
  private elapsed = 0;
  private x = ManualSimulation.START[0];
  private y = ManualSimulation.START[1];
  private theta = 0;
  private v = 0;
  private w = 0;
  private trailPoints: Vec2[] = [];
  private obstacle: Obstacle | null = null;
  private currentState: StateCode = 'IDLE';
  private lastCause = 'MODE_SWITCH';
  private lastCommandAt = 0;
  private commandStart: number | null = null;
  private reactionTime: number | null = null;
  private previousCommand: ManualCommand = 'NONE';

  constructor(private readonly ctx: SimContext) {}

  get current(): ScriptStep { return SCRIPT[this.index]; }
  get stepTime(): number { return this.elapsed; }
  get state(): StateCode { return this.currentState; }
  get cause(): string { return this.lastCause; }
  get position(): Vec2 { return [this.x, this.y]; }
  get heading(): number { return this.theta; }
  get linear(): number { return this.v; }
  get angular(): number { return this.w; }
  get trail(): readonly Vec2[] { return this.trailPoints; }
  get person(): Obstacle | null { return this.obstacle; }
  /** 명령 후 목표 속도 90% 에 닿기까지 걸린 시간(s) */
  get reaction(): number | null { return this.reactionTime; }

  /** 실제로 적용되는 명령: 사람 감지 정지 중이면 손동작과 관계없이 STOP */
  get command(): ManualCommand {
    return this.currentState === 'STOPPED_BY_PERSON' ? 'STOP' : this.current.command;
  }

  personDistance(): number {
    return this.obstacle ? Math.max(0, distance(this.obstacle.at, this.position) - ManualSimulation.PERSON_RADIUS) : 0;
  }

  /** 화면에 보여 줄 '마지막 조종 명령 후' 시간 */
  holdAge(): number {
    if (isMotion(this.current.command)) return ((this.ctx.time * 5) % 1) * 0.2;
    return Math.max(0, this.ctx.time - this.lastCommandAt);
  }

  /** 계기판용 값: 1초 넘으면 1로 고정 */
  instrumentAge(): number {
    const raw = Math.max(0, this.ctx.time - this.lastCommandAt);
    return raw > 1 ? 1 : this.holdAge();
  }

  start(): void {
    this.reset();
    this.lastCommandAt = this.ctx.time;
    this.reactionTime = null;
    this.enter(0);
  }

  step(dt: number): void {
    this.elapsed += dt;
    if (this.elapsed >= this.current.duration) {
      if (this.current.spawnPerson) this.spawnPerson();
      this.enter(this.index + 1 >= SCRIPT.length ? LOOP_FROM : this.index + 1);
    }
    this.integrate(dt, ...this.targetVelocity());
    this.ctx.log.expireVoice(this.ctx.time, this.currentState === 'STOPPED_BY_PERSON');
  }

  private targetVelocity(): [number, number] {
    const s = this.current, spec = COMMANDS[s.command];
    if (s.state === 'STOPPED_BY_PERSON') return [0, 0];
    const blocked = this.obstacle && s.state === 'MANUAL' && spec.linear > 0 && this.personDistance() < ManualSimulation.SAFETY_GAP;
    return [blocked ? 0 : spec.linear, spec.angular];
  }

  private integrate(dt: number, targetV: number, targetW: number): void {
    const t = this.ctx.time;
    if (targetV || targetW) this.lastCommandAt = t;
    const a = 1 - Math.exp(-dt / ManualSimulation.RESPONSE_TIME);
    this.v += (targetV - this.v) * a;
    this.w += (targetW - this.w) * a;
    if (this.commandStart != null) {
      const goal = Math.max(targetV, Math.abs(targetW)), now = Math.max(this.v, Math.abs(this.w));
      if (goal > 0 && now >= goal * 0.9) {
        this.reactionTime = t - this.commandStart;
        this.commandStart = null;
      }
    }
    this.theta -= this.w * dt;
    const m = ManualSimulation.WALL_MARGIN;
    this.x = clamp(this.x + Math.cos(this.theta) * this.v * dt, MANUAL_AREA.x0 + m, MANUAL_AREA.x1 - m);
    this.y = clamp(this.y + Math.sin(this.theta) * this.v * dt, MANUAL_AREA.y0 + m, MANUAL_AREA.y1 - m);
    const last = this.trailPoints[this.trailPoints.length - 1];
    if (!last || distance(last, this.position) > ManualSimulation.TRAIL_STEP) {
      this.trailPoints.push(this.position);
      if (this.trailPoints.length > ManualSimulation.TRAIL_LIMIT) this.trailPoints.shift();
    }
  }

  private spawnPerson(): void {
    const ahead = ManualSimulation.PERSON_AHEAD;
    this.obstacle = {
      at: [this.x + Math.cos(this.theta) * ahead, this.y + Math.sin(this.theta) * ahead],
      heading: this.theta + Math.PI / 2,
    };
  }

  private reset(): void {
    [this.x, this.y] = ManualSimulation.START;
    this.theta = this.v = this.w = 0;
    this.trailPoints = [this.position];
    this.obstacle = null;
  }

  private enter(index: number): void {
    this.index = index;
    this.elapsed = 0;
    const s = this.current;
    if (index === LOOP_FROM) this.reset();
    this.currentState = s.state;
    if (s.event) {
      this.ctx.log.record({ time: this.ctx.time, ...s.event });
      this.lastCause = s.event.cause;
    }
    if (s.clearPerson) this.obstacle = null;
    if (s.command !== this.previousCommand) {
      this.commandStart = isMotion(s.command) ? this.ctx.time : null;
      this.previousCommand = s.command;
    }
  }
}
