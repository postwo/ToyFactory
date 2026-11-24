import { HistoryStore } from '../../../shared/lib/RingBuffer';
import { Store } from '../../../shared/lib/Store';
import { RobotArm } from '../domain/RobotArm';
import { AutoPresenter } from '../presentation/AutoPresenter';
import { InstrumentPanel } from '../presentation/Instrument';
import { AUTO_INSTRUMENTS, MANUAL_INSTRUMENTS } from '../presentation/instrumentSpecs';
import { applyPlacement, NO_POSE_SOURCE, type RobotPoseSource } from '../link';
import type { LivePresenter } from '../presentation/LivePresenter';
import { ManualPresenter } from '../presentation/ManualPresenter';
import { TopicMonitor } from '../presentation/TopicMonitor';
import type { ArmScene, DialScene, LiveSnapshot, Mode, PlanScene } from '../presentation/types';
import { AutoSimulation } from '../simulation/AutoSimulation';
import { ManualSimulation } from '../simulation/ManualSimulation';
import { SimContext, type Simulation } from '../simulation/SimContext';

/**
 * 애니메이션 루프를 돌리며 지금 모드의 시뮬레이션을 진행시킵니다.
 * - 매 프레임: onFrame 구독자(캔버스)에게 알림
 * - 0.1초마다: live 저장소에 새 스냅샷 발행(DOM)
 */
export class SimulationEngine {
  static readonly PUBLISH_INTERVAL = 0.1;
  static readonly MAX_STEP = 0.1;
  static readonly HISTORY_LENGTH = 80;

  readonly live: Store<LiveSnapshot>;

  private readonly ctx = new SimContext();
  private readonly auto: AutoSimulation;
  private readonly manual: ManualSimulation;
  private readonly autoPresenter: AutoPresenter;
  private readonly manualPresenter: ManualPresenter;
  private readonly frameListeners = new Set<() => void>();

  private mode: Mode = 'AUTO';
  private paused = false;
  private visible = true;
  private rafId: number | null = null;
  private lastTime = 0;
  private sincePublish = 0;

  /** poseSource 에 값이 있으면 LIMO 는 그 위치로 그리고, 없으면 시뮬레이션 값을 씁니다. */
  constructor(private readonly poseSource: RobotPoseSource = NO_POSE_SOURCE) {
    const arm = new RobotArm();
    const histories = new HistoryStore(SimulationEngine.HISTORY_LENGTH);
    const topics = new TopicMonitor();
    this.auto = new AutoSimulation(this.ctx, arm);
    this.manual = new ManualSimulation(this.ctx);
    this.autoPresenter = new AutoPresenter(this.ctx, this.auto, arm, new InstrumentPanel(AUTO_INSTRUMENTS, histories), topics);
    this.manualPresenter = new ManualPresenter(this.ctx, this.auto, this.manual, new InstrumentPanel(MANUAL_INSTRUMENTS, histories), topics);
    this.live = new Store(this.presenter.present(this.paused));
  }

  start(): void {
    if (this.rafId != null) return;
    this.lastTime = performance.now();
    this.rafId = requestAnimationFrame(this.tick);
  }

  stop(): void {
    if (this.rafId != null) cancelAnimationFrame(this.rafId);
    this.rafId = null;
  }

  setMode(next: Mode): void {
    if (next === this.mode) return;
    this.mode = next;
    if (next === 'MANUAL') {
      this.manual.start();
    } else {
      this.ctx.log.record({ time: this.ctx.time, from: 'MANUAL', to: 'IDLE', cause: 'MODE_SWITCH', voice: 'MODE_AUTO' });
      this.auto.reset('MODE_SWITCH');
    }
    this.publish();
  }

  togglePause(): void {
    this.paused = !this.paused;
    this.publish();
  }

  /** 실시간 탭이 안 보이면 그리기와 발행을 멈춥니다(시뮬레이션은 계속). */
  setVisible(visible: boolean): void {
    this.visible = visible;
  }

  readonly onFrame = (listener: () => void): (() => void) => {
    this.frameListeners.add(listener);
    return () => {
      this.frameListeners.delete(listener);
    };
  };

  readonly planScene = (): PlanScene => applyPlacement(this.presenter.planScene(), this.poseSource.current(performance.now()));
  readonly armScene = (): ArmScene => this.autoPresenter.armScene();
  readonly dialScene = (): DialScene => this.manualPresenter.dialScene();

  private get presenter(): LivePresenter {
    return this.mode === 'MANUAL' ? this.manualPresenter : this.autoPresenter;
  }

  private get simulation(): Simulation {
    return this.mode === 'MANUAL' ? this.manual : this.auto;
  }

  private publish(): void {
    this.live.set(this.presenter.present(this.paused));
  }

  private readonly tick = (now: number): void => {
    const dt = Math.min(SimulationEngine.MAX_STEP, (now - this.lastTime) / 1000);
    this.lastTime = now;
    if (!this.paused) {
      this.ctx.advance(dt);
      this.simulation.step(dt);
    }
    if (this.visible) {
      this.frameListeners.forEach((listener) => listener());
      this.sincePublish += dt;
      if (this.sincePublish > SimulationEngine.PUBLISH_INTERVAL) {
        this.sincePublish = 0;
        this.publish();
      }
    }
    this.rafId = requestAnimationFrame(this.tick);
  };
}
