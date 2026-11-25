import { formatClock } from '../../../shared/lib/math';
import { STATES, VOICE, priorityOf, voiceTone, type StateCode } from '../domain/vocabulary';
import type { AutoSimulation } from '../simulation/AutoSimulation';
import type { SimContext } from '../simulation/SimContext';
import { DETECTION_KINDS, type DetectionKind } from './catalog';
import type { InstrumentPanel, InstrumentValues } from './Instrument';
import type { TopicMonitor } from './TopicMonitor';
import type { DetectionView, LivePanel, LiveSnapshot, StatusView, VoiceView } from './types';

/**
 * 시뮬레이션 상태를 화면용 스냅샷·장면으로 바꾸는 표현 모델의 기반 클래스.
 * 음성, 이벤트, 토픽, 우선순위처럼 모드와 무관한 부분은 여기서 만들고
 * 화면마다 다른 부분은 하위 클래스(AutoPresenter)가 채웁니다.
 */
export abstract class LivePresenter {
  protected constructor(
    protected readonly ctx: SimContext,
    protected readonly auto: AutoSimulation,
    private readonly instruments: InstrumentPanel,
    private readonly topics: TopicMonitor,
  ) {}

  present(paused: boolean): LiveSnapshot {
    const status = this.status(this.currentState());
    return {
      paused,
      status,
      destination: this.destination(),
      cycles: this.auto.cycles,
      clock: this.ctx.clock,
      position: this.positionText(),
      voice: this.voice(),
      instruments: this.instruments.read(this.instrumentValues()),
      detections: this.detections(),
      events: this.ctx.log.events,
      topics: this.topics.read(this.ctx.time),
      priority: priorityOf(status.state),
      panel: this.panel(status),
    };
  }

  protected abstract currentState(): StateCode;
  protected abstract destination(): string;
  protected abstract positionText(): string;
  protected abstract instrumentValues(): InstrumentValues;
  protected abstract detections(): DetectionView[];
  protected abstract panel(status: StatusView): LivePanel;

  protected status(state: StateCode): StatusView {
    const info = STATES[state];
    return { state, tone: info.tone, title: info.label, detail: `${state} · ${this.causeText()}` };
  }

  protected abstract causeText(): string;

  protected webcamFps(): number {
    return 28.6 + Math.sin(this.ctx.time) * 0.8;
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

