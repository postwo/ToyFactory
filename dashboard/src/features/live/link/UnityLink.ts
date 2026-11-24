import type { UnityLinkConfig } from '../../../config/env';
import { Store } from '../../../shared/lib/Store';
import { browserTimers, type RosbridgeClient, type Timers } from '../../../shared/rosbridge';
import type { CoordinateMapper } from './CoordinateMapper';
import type { PoseParser } from './PoseParser';
import type { PoseTracker } from './PoseTracker';
import type { RobotPlacement, RobotPoseSource } from './RobotPlacement';

/** disabled 꺼짐 · connecting 접속 중 · waiting 접속했지만 값 없음 · live 수신 중 · stale 값이 끊김 · offline 접속 실패 */
export type UnityLinkState = 'disabled' | 'connecting' | 'waiting' | 'live' | 'stale' | 'offline';

export type LinkSettings = Pick<
  UnityLinkConfig,
  'enabled' | 'groundTruthTopic' | 'groundTruthType' | 'throttleMs' | 'staleMs'
>;

/**
 * Unity 가 /sim/ground_truth 로 내보내는 LIMO 위치를 받아 평면도에 건네는 어댑터.
 * 연결(RosbridgeClient) → 해석(PoseParser) → 좌표 변환(CoordinateMapper) → 보간(PoseTracker) 순으로 이어 줍니다.
 */
export class UnityLink implements RobotPoseSource {
  readonly state: Store<UnityLinkState>;

  private stopTimer: (() => void) | null = null;
  private unsubscribe: (() => void) | null = null;
  private readonly stopListening: () => void;

  constructor(
    private readonly settings: LinkSettings,
    private readonly client: RosbridgeClient,
    private readonly parser: PoseParser,
    private readonly mapper: CoordinateMapper,
    private readonly tracker: PoseTracker,
    private readonly now: () => number = () => performance.now(),
    private readonly timers: Timers = browserTimers,
  ) {
    this.state = new Store<UnityLinkState>(settings.enabled ? 'connecting' : 'disabled');
    this.stopListening = client.state.subscribe(() => this.refresh());
  }

  start(): void {
    if (!this.settings.enabled || this.unsubscribe) return;
    this.unsubscribe = this.client.subscribe(
      { topic: this.settings.groundTruthTopic, type: this.settings.groundTruthType, throttleMs: this.settings.throttleMs },
      (message) => this.receive(message),
    );
    this.client.start();
    // 값이 끊기는 것은 이벤트가 없으므로 주기적으로 확인합니다.
    this.stopTimer = this.timers.every(Math.max(100, this.settings.staleMs / 4), () => this.refresh());
  }

  stop(): void {
    this.stopTimer?.();
    this.stopTimer = null;
    this.unsubscribe?.();
    this.unsubscribe = null;
    this.client.stop();
    this.tracker.reset();
    this.refresh();
  }

  dispose(): void {
    this.stop();
    this.stopListening();
  }

  current(nowMs: number): RobotPlacement | null {
    return this.tracker.current(nowMs);
  }

  private receive(message: unknown): void {
    const pose = this.parser.parse(message);
    if (!pose) return;
    this.tracker.push(this.mapper.toPlan(pose), this.now());
    this.refresh();
  }

  private refresh(): void {
    const next = this.resolve();
    if (next !== this.state.getSnapshot()) this.state.set(next);
  }

  private resolve(): UnityLinkState {
    if (!this.settings.enabled) return 'disabled';
    const connection = this.client.state.getSnapshot();
    if (connection === 'closed') return 'offline';
    if (connection !== 'open') return 'connecting';
    const age = this.tracker.ageMs(this.now());
    if (age == null) return 'waiting';
    return age > this.settings.staleMs ? 'stale' : 'live';
  }
}
