import { toDegrees } from '../../../shared/lib/math';
import type { Tone } from '../../../shared/ui/tone';
import { COMMANDS, MANUAL_GESTURES, RECOGNITION } from '../domain/manualControl';
import type { StateCode } from '../domain/vocabulary';
import type { AutoSimulation } from '../simulation/AutoSimulation';
import { ManualSimulation } from '../simulation/ManualSimulation';
import type { SimContext } from '../simulation/SimContext';
import { COMMAND_MAP } from './catalog';
import type { InstrumentPanel, InstrumentValues } from './Instrument';
import { LivePresenter } from './LivePresenter';
import type { TopicMonitor } from './TopicMonitor';
import type { DetectionView, DialScene, GestureView, ModePanel, PadView, PlanScene, StatusView } from './types';

export class ManualPresenter extends LivePresenter {
  readonly mode = 'MANUAL' as const;

  constructor(ctx: SimContext, auto: AutoSimulation, private readonly manual: ManualSimulation, instruments: InstrumentPanel, topics: TopicMonitor) {
    super(ctx, auto, instruments, topics);
  }

  planScene(): PlanScene {
    const m = this.manual, state = m.state, person = m.person;
    return {
      ...this.workcell(),
      robot: { at: m.position, heading: m.heading, tone: this.stateTone(), cargo: this.auto.cargo },
      trail: m.trail.length > 1 ? { points: m.trail, tone: 'manual', opacity: 0.6, width: 0.05, minWidth: 4 } : null,
      cone: Math.abs(m.linear) > 0.02 || this.personStop ? { alert: state !== 'FOLLOWING' } : null,
      manualArea: true,
      person: person ? { at: person.at, heading: person.heading, distance: m.personDistance() } : null,
      worker: null,
      stopSign: false,
    };
  }

  dialScene(): DialScene {
    return { linear: this.manual.linear, angular: this.manual.angular };
  }

  protected currentState(): StateCode {
    return this.manual.state;
  }

  protected causeText(): string {
    return this.manual.cause;
  }

  protected status(state: StateCode): StatusView {
    const base = super.status(state);
    if (state !== 'IDLE') return base;
    return { ...base, title: '모드 전환 중', detail: `IDLE · OK_SIGN ${this.manual.stepTime.toFixed(1)} / 2.0 s` };
  }

  protected destination(): string {
    return '—';
  }

  protected positionText(): string {
    const [x, y] = this.manual.position;
    return `x ${x.toFixed(2)} m · y ${y.toFixed(2)} m · θ ${(toDegrees(-this.manual.heading) % 360).toFixed(0)}°`;
  }

  protected gesture(): GestureView {
    const m = this.manual, step = m.current, spec = MANUAL_GESTURES[step.gesture], t = m.stepTime;
    const { confidence, votes } = this.recognition();
    const action =
      step.gesture === 'OK_SIGN' ? (t < 2 ? `유지 ${t.toFixed(1)} / 2.0 s → MODE_SWITCH` : 'MODE_SWITCH')
      : step.gesture === 'NONE' ? 'NONE → 정지'
      : step.gesture === 'CLOSED' ? 'STOP → 정지'
      : `${m.command} · ${COMMANDS[step.command].label}`;
    const resting = step.gesture === 'NONE' || step.gesture === 'CLOSED';
    const tone: Tone = resting ? 'hold' : votes >= RECOGNITION.votes ? 'manual' : 'wait';
    return this.gestureView({ name: spec.label, code: spec.code, action, confidence, votes, tone, zone: spec.zone, offsetX: spec.offsetX });
  }

  protected instrumentValues(): InstrumentValues {
    const m = this.manual;
    return {
      mv: m.linear,
      mw: m.angular,
      rt: m.reaction != null ? m.reaction * 1000 : null,
      age: m.instrumentAge(),
      mconf: this.recognition().confidence,
      mfps: this.webcamFps(),
    };
  }

  protected detections(): DetectionView[] {
    return this.manual.person ? [this.detection('PERSON', this.manual.personDistance(), 0.9, true)] : [];
  }

  protected panel(): ModePanel {
    const m = this.manual, state = m.state, command = m.command, gesture = m.current.gesture;
    const stopped = command === 'NONE' || command === 'STOP';
    const commands = COMMAND_MAP.map((entry) => ({
      ...entry,
      active:
        (entry.command === command && command !== 'NONE')
        || (entry.command === 'STOP' && stopped && state !== 'IDLE')
        || (entry.command === 'MODE_SWITCH' && gesture === 'OK_SIGN'),
    }));
    return { kind: 'manual', tone: this.stateTone(), commands, pad: this.pad() };
  }

  private get personStop(): boolean {
    return this.manual.state === 'STOPPED_BY_PERSON';
  }

  private stateTone(): Tone {
    return this.personStop ? 'alert' : 'manual';
  }

  private pad(): PadView {
    const m = this.manual, command = m.command, age = m.holdAge();
    return {
      tone: this.stateTone(),
      commandLabel: this.personStop ? '사람 감지 정지' : COMMANDS[command].label,
      commandCode: `/hand_action ${command}${this.personStop ? ' · 엄지 척 유지 중이지만 정지' : ''}`,
      holdAge: age,
      holdRatio: Math.min(1, age / ManualSimulation.HOLD_LIMIT),
      reaction: m.reaction != null ? `반응 ${Math.round(m.reaction * 1000)} ms` : '반응 —',
      linear: m.linear,
      angular: m.angular,
      activeRow: m.state !== 'IDLE' ? (command === 'NONE' ? 'STOP' : command) : null,
    };
  }

  private recognition(): { confidence: number; votes: number } {
    const step = this.manual.current;
    if (step.gesture === 'NONE') return { confidence: 0.93, votes: RECOGNITION.window };
    return {
      confidence: 0.82 + Math.sin(this.ctx.time * 3) * 0.05,
      votes: Math.min(RECOGNITION.window, 6 + Math.floor(this.manual.stepTime * 8)),
    };
  }
}
