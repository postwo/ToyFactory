import type { UnityLinkConfig } from '../../../config/env';
import { Store } from '../../../shared/lib/Store';
import { browserTimers, type RosbridgeClient, type Timers } from '../../../shared/rosbridge';
import type { CoordinateMapper } from './CoordinateMapper';
import { resolveLinkState, type UnityLinkState } from './linkState';
import type { PoseParser } from './PoseParser';
import type { PoseTracker } from './PoseTracker';
import type { RobotPlacement, RobotPoseSource } from './RobotPlacement';

export type LinkSettings = Pick<
  UnityLinkConfig,
  'enabled' | 'groundTruthTopic' | 'groundTruthType' | 'throttleMs' | 'staleMs'
>;

/**
 * Unity 가 /sim/ground_truth 로 내보내는 LIMO 위치를 받아 평면도에 건네는 어댑터.
 * 연결(RosbridgeClient) → 해석(PoseParser) → 좌표 변환(CoordinateMapper) → 보간(PoseTracker) 순으로 이어 줍니다.
 * 연결 자체를 켜고 끄는 일은 하지 않습니다. 같은 연결을 영상 수신(VideoFeed)과 나눠 쓰기 때문입니다.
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
    this.state = new Store<UnityLinkState>(this.resolve());
    this.stopListening = client.state.subscribe(() => this.refresh());
  }

  start(): void {
    if (!this.settings.enabled || this.unsubscribe) return;
    this.unsubscribe = this.client.subscribe(
      { topic: this.settings.groundTruthTopic, type: this.settings.groundTruthType, throttleMs: this.settings.throttleMs },
      (message) => this.receive(message),
    );
    // 값이 끊기는 것은 이벤트가 없으므로 주기적으로 확인합니다.
    this.stopTimer = this.timers.every(Math.max(100, this.settings.staleMs / 4), () => this.refresh());
  }

  stop(): void {
    this.stopTimer?.();
    this.stopTimer = null;
    this.unsubscribe?.();
    this.unsubscribe = null;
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
    return resolveLinkState({
      enabled: this.settings.enabled,
      connection: this.client.state.getSnapshot(),
      ageMs: this.tracker.ageMs(this.now()),
      staleMs: this.settings.staleMs,
    });
  }
}
