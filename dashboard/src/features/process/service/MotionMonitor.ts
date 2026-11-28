import { systemClock, type Clock } from '../../../shared/lib/clock';
import { toDegrees } from '../../../shared/lib/math';
import { Store } from '../../../shared/lib/Store';
import { browserTimers, type Timers, type TopicSource } from '../../../shared/rosbridge';
import { MotionTracker, type Motion } from './MotionTracker';

export interface RobotMotion {
  readonly limo: Motion;
  readonly fr5: Motion;
}

/** 멈춤으로 보는 흔들림 한계. 실기에서 확인해 조정해야 합니다. */
export const STILL_LIMITS = { limoLinearMps: 0.01, limoAngularRadps: 0.03, fr5JointDeg: 0.1 } as const;

const THROTTLE_MS = 100;
const REFRESH_MS = 250;

type Fields = Readonly<Record<string, any>>;

/** [선속도, 각속도] */
function odometrySample(message: unknown): number[] | null {
  const twist = (message as Fields | null)?.twist?.twist;
  const values = [twist?.linear?.x, twist?.angular?.z];
  return values.every((v) => Number.isFinite(v)) ? (values as number[]) : null;
}

/** 관절 각도(도) */
function jointSample(message: unknown): number[] | null {
  const position = (message as Fields | null)?.position;
  if (!Array.isArray(position) || !position.length || !position.every((v) => Number.isFinite(v))) return null;
  return (position as number[]).map(toDegrees);
}

/** 정지 명령 뒤에 로봇이 실제로 멈췄는지를 로봇이 보내는 값으로 확인합니다. */
export class MotionMonitor {
  readonly motion = new Store<RobotMotion>({ limo: 'unknown', fr5: 'unknown' });

  // 속도는 값 자체가, 관절은 값의 변화가 움직임입니다.
  private readonly limo = new MotionTracker((samples) => samples.some(([linear = 0, angular = 0]) =>
    Math.abs(linear) > STILL_LIMITS.limoLinearMps || Math.abs(angular) > STILL_LIMITS.limoAngularRadps));

  private readonly fr5 = new MotionTracker((samples) => samples[0]!.some((_, joint) => {
    const angles = samples.map((sample) => sample[joint] ?? 0);
    return Math.max(...angles) - Math.min(...angles) > STILL_LIMITS.fr5JointDeg;
  }));

  private cleanups: Array<() => void> = [];

  constructor(
    private readonly source: TopicSource,
    private readonly topics: { readonly odometry: string; readonly joints: string },
    private readonly clock: Clock = systemClock,
    private readonly timers: Timers = browserTimers,
  ) {}

  start(): void {
    if (this.cleanups.length) return;
    this.cleanups = [
      this.watch(this.topics.odometry, 'nav_msgs/Odometry', this.limo, odometrySample),
      this.watch(this.topics.joints, 'sensor_msgs/JointState', this.fr5, jointSample),
      this.timers.every(REFRESH_MS, () => this.refresh()),
    ];
  }

  stop(): void {
    this.cleanups.forEach((cleanup) => cleanup());
    this.cleanups = [];
  }

  refresh(): void {
    const now = this.clock.now();
    const next = { limo: this.limo.read(now), fr5: this.fr5.read(now) };
    const previous = this.motion.getSnapshot();
    if (next.limo !== previous.limo || next.fr5 !== previous.fr5) this.motion.set(next);
  }

  private watch(topic: string, type: string, tracker: MotionTracker, parse: (message: unknown) => number[] | null): () => void {
    return this.source.subscribe({ topic, type, throttleMs: THROTTLE_MS }, (message) => {
      const sample = parse(message);
      if (!sample) return;
      tracker.add(this.clock.now(), sample);
      this.refresh();
    });
  }
}
