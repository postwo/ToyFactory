import { clamp, signed, toDegrees } from '../../../shared/lib/math';
import type { Tone } from '../../../shared/ui/tone';
import { RobotArm } from '../domain/RobotArm';
import type { CameraZone } from '../domain/manualControl';
import { STATES, type StateCode } from '../domain/vocabulary';
import { TRACK, UNLOAD_WORKER, PERSON_SPOT } from '../domain/world';
import type { AutoSimulation } from '../simulation/AutoSimulation';
import type { SimContext } from '../simulation/SimContext';
import { FLOW_STEPS } from './catalog';
import type { InstrumentPanel, InstrumentValues } from './Instrument';
import { LivePresenter } from './LivePresenter';
import type { TopicMonitor } from './TopicMonitor';
import type { ArmScene, ArmStatus, ArmView, DetectionView, FlowStepView, GestureView, ModePanel, PlanScene, StatusView } from './types';

type Hand = 'OPEN' | 'CLOSED' | 'NONE';

const HAND_TEXT: Readonly<Record<Hand, readonly [string, string]>> = {
  OPEN: ['손 펴기', '반복 시작 · START'],
  CLOSED: ['주먹', '정지 · STOP'],
  NONE: ['손 없음', '상태 유지'],
};
const UNLOAD_HAND_TEXT: Partial<Record<Hand, readonly [string, string]>> = {
  CLOSED: ['주먹 (상자 쥠)', 'LIMO 구역 · CARRY_START'],
  OPEN: ['손 펴기', '하역 구역 · UNLOADED'],
};
const ARM_TONE: Readonly<Record<ArmStatus, Tone>> = { IDLE: 'hold', BUSY: 'go', DONE: 'go', FAILED: 'fault' };
const TRAVEL_STATES: readonly StateCode[] = ['FOLLOWING', 'STOPPED_BY_PERSON', 'STOP_SIGN_WAIT'];
const TRAIL_STATES: readonly StateCode[] = [...TRAVEL_STATES, 'UNLOAD_WAIT'];

export class AutoPresenter extends LivePresenter {
  readonly mode = 'AUTO' as const;

  constructor(ctx: SimContext, auto: AutoSimulation, private readonly arm: RobotArm, instruments: InstrumentPanel, topics: TopicMonitor) {
    super(ctx, auto, instruments, topics);
  }

  planScene(): PlanScene {
    const a = this.auto, state = a.state, tone = STATES[state].tone, pos = a.position;
    return {
      ...this.workcell(),
      robot: { at: a.robotAt, heading: a.heading, tone, cargo: a.cargo },
      trail: TRAIL_STATES.includes(state)
        ? { points: TRACK.sample(0, pos, Math.max(2, Math.ceil(pos * 360))), tone, opacity: 0.55, width: 0.09, minWidth: 8 }
        : null,
      cone: state === 'FOLLOWING' || state === 'STOPPED_BY_PERSON' ? { alert: state !== 'FOLLOWING' } : null,
      manualArea: false,
      person: a.personVisible ? { at: PERSON_SPOT, heading: Math.PI / 2, distance: a.personDistance() } : null,
      worker: a.phase.unload ? UNLOAD_WORKER : null,
      stopSign: !!a.phase.sign,
    };
  }

  armScene(): ArmScene {
    const a = this.auto, pose = a.armPose();
    return {
      pose, joints: this.arm.solve(pose.side), shelf: a.shelf, slot: a.slot, cargo: a.cargo, docked: a.docked,
      lowerGuide: pose.program === 'load' && pose.progress > 0.6 && pose.progress < RobotArm.RELEASE_AT,
    };
  }

  protected currentState(): StateCode {
    return this.auto.state;
  }

  protected causeText(): string {
    return this.auto.cause;
  }

  protected destination(): string {
    return ['—', '1 창고', '2 하역'][this.auto.phase.destination];
  }

  protected positionText(): string {
    const route = ['정지', '2 → 1', '1 → 2'][this.auto.phase.destination];
    return `s = ${(this.auto.position % 1).toFixed(3)} · 경로 ${route}`;
  }

  protected gesture(): GestureView {
    const a = this.auto, key = a.phaseKey, pt = a.phaseTime, f = a.progress, t = this.ctx.time;
    let hand: Hand = 'NONE';
    let zone: CameraZone | null = null;
    if ((key === 'IDLE' && pt > 1.2) || (key === 'EMPTY' && pt > 3.6) || (key === 'LOAD' && pt < 0.6)) [hand, zone] = ['OPEN', 'cmd'];
    if (a.phase.unload) {
      [hand, zone] = f < 0.4 ? ['NONE', null] : f < 0.6 ? ['CLOSED', 'limo'] : f < 0.8 ? ['OPEN', 'unload'] : ['NONE', null];
    }
    const [name, action] = (a.phase.unload && UNLOAD_HAND_TEXT[hand]) || HAND_TEXT[hand];
    const idle = hand === 'NONE';
    const confidence = idle ? 0.92 : 0.8 + Math.sin(t * 3) * 0.06;
    const votes = idle ? 10 : Math.min(10, 5 + Math.floor((t * 10) % 6));
    const tone: Tone = hand !== 'OPEN' ? 'hold' : votes >= 7 ? 'go' : 'wait';
    return this.gestureView({ name, code: hand, action, confidence, votes, tone, zone });
  }

  protected instrumentValues(): InstrumentValues {
    const t = this.ctx.time, pos = this.auto.position;
    const moving = this.auto.state === 'FOLLOWING';
    const curve = moving && (pos % 0.5 < 0.12 || pos % 0.5 > 0.38);
    return {
      v: moving ? 0.3 + Math.sin(t * 2.3) * 0.012 : 0,
      w: moving ? (curve ? 0.31 : 0) + Math.sin(t * 3.1) * 0.02 : 0,
      le: moving ? Math.sin(t * 1.7) * 0.08 + Math.sin(t * 5.1) * 0.03 : 0,
      fr: moving ? Math.max(0, 2 + Math.sin(t * 0.9) * 2) : 0,
      yl: 41 + Math.sin(t * 1.3) * 5 + (Math.sin(t * 7.7) > 0.95 ? 18 : 0),
      fps: this.webcamFps(),
    };
  }

  protected detections(): DetectionView[] {
    const list: DetectionView[] = [];
    if (this.auto.personVisible) list.push(this.detection('PERSON', this.auto.personDistance(), 0.88, true));
    if (this.auto.phase.sign) list.push(this.detection('STOP_SIGN', 1.1, 0.79, false));
    return list;
  }

  protected panel(status: StatusView): ModePanel {
    return { kind: 'auto', flow: this.flow(status), arm: this.armView() };
  }

  private flow({ state, tone }: StatusView): FlowStepView[] {
    const a = this.auto, destination = a.phase.destination, pos = a.position;
    const current = state === 'IDLE' ? 0 : state === 'LOADING' ? 1 : state === 'UNLOAD_WAIT' ? 3 : destination === 1 ? 4 : 2;
    const progress = TRAVEL_STATES.includes(state) ? (destination === 2 ? pos / 0.5 : (pos - 0.5) / 0.5) : a.progress;
    const showState = tone !== 'go' && state !== 'IDLE' && state !== 'UNLOAD_WAIT';
    return FLOW_STEPS.map((step, i) => ({
      title: step.title,
      byHuman: step.byHuman,
      status: i < current ? 'done' : i === current ? 'now' : 'todo',
      progress: i === current ? Math.round(clamp(progress, 0, 1) * 100) : 0,
      subtitle: i === current && showState ? STATES[state].label : step.subtitle,
    }));
  }

  private armView(): ArmView {
    const a = this.auto, pose = a.armPose(), f = pose.progress;
    const status: ArmStatus = pose.program === 'load'
      ? (f < RobotArm.RELEASE_AT ? 'BUSY' : 'DONE')
      : pose.program === 'fail' ? (f >= RobotArm.FAIL_AT ? 'FAILED' : 'BUSY') : 'IDLE';
    const joints = this.arm.solve(pose.side);
    return {
      status,
      tone: ARM_TONE[status],
      step: pose.label,
      slot: a.nextBox < 0 ? '선반 비어 있음' : `다음 상자 ${a.nextBox + 1}단 · 남은 ${a.boxesLeft}개`,
      joints: {
        yaw: `${signed(this.arm.yawDegrees(pose), 0)}°`,
        shoulder: `${toDegrees(joints.q2).toFixed(0)}°`,
        elbow: `${toDegrees(joints.q3).toFixed(0)}°`,
        grip: pose.grip > 0.5 ? '열림' : '닫힘',
      },
    };
  }
}
