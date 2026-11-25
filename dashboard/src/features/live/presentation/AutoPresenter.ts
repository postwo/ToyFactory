import { clamp, signed, toDegrees } from '../../../shared/lib/math';
import type { Tone } from '../../../shared/ui/tone';
import { RobotArm } from '../domain/RobotArm';
import { STATES, type StateCode } from '../domain/vocabulary';
import type { AutoSimulation } from '../simulation/AutoSimulation';
import type { SimContext } from '../simulation/SimContext';
import { FLOW_STEPS } from './catalog';
import type { InstrumentPanel, InstrumentValues } from './Instrument';
import { LivePresenter } from './LivePresenter';
import type { TopicMonitor } from './TopicMonitor';
import type { ArmScene, ArmStatus, ArmView, DetectionView, FlowStepView, LivePanel, StatusView } from './types';

const ARM_TONE: Readonly<Record<ArmStatus, Tone>> = { IDLE: 'hold', BUSY: 'go', DONE: 'go', FAILED: 'fault' };
const TRAVEL_STATES: readonly StateCode[] = ['FOLLOWING', 'STOPPED_BY_PERSON', 'STOP_SIGN_WAIT'];

export class AutoPresenter extends LivePresenter {

  constructor(ctx: SimContext, auto: AutoSimulation, private readonly arm: RobotArm, instruments: InstrumentPanel, topics: TopicMonitor) {
    super(ctx, auto, instruments, topics);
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

  protected panel(status: StatusView): LivePanel {
    return { flow: this.flow(status), arm: this.armView() };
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
