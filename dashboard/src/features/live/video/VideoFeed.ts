import type { UnityVideoConfig } from '../../../config/env';
import { Store } from '../../../shared/lib/Store';
import { browserTimers, type RosbridgeClient, type Timers } from '../../../shared/rosbridge';
import { resolveLinkState, type UnityLinkState } from '../link';
import type { FrameParser, VideoFrame } from './FrameParser';

export type VideoSettings = Pick<UnityVideoConfig, 'enabled' | 'topic' | 'type' | 'throttleMs' | 'staleMs'>;

/**
 * Unity 카메라 영상 토픽 하나를 받아 마지막 프레임을 보관합니다.
 * 연결은 위치 연동(UnityLink)과 같은 RosbridgeClient 를 나눠 쓰므로 연결을 켜고 끄지 않고 구독만 합니다.
 * 토픽 하나당 VideoFeed 하나이므로, 카메라를 늘릴 때는 설정만 다르게 해서 하나 더 만들면 됩니다.
 */
export class VideoFeed {
  readonly frame = new Store<VideoFrame | null>(null);
  readonly state: Store<UnityLinkState>;

  private lastReceivedMs: number | null = null;
  private stopTimer: (() => void) | null = null;
  private unsubscribe: (() => void) | null = null;
  private readonly stopListening: () => void;

  constructor(
    private readonly settings: VideoSettings,
    private readonly client: RosbridgeClient,
    private readonly parser: FrameParser,
    private readonly now: () => number = () => performance.now(),
    private readonly timers: Timers = browserTimers,
  ) {
    this.state = new Store<UnityLinkState>(this.resolve());
    this.stopListening = client.state.subscribe(() => this.refresh());
  }

  /** 화면 제목 옆에 보여 줄 구독 토픽 이름 */
  get topic(): string {
    return this.settings.topic;
  }

  start(): void {
    if (!this.settings.enabled || this.unsubscribe) return;
    this.unsubscribe = this.client.subscribe(
      { topic: this.settings.topic, type: this.settings.type, throttleMs: this.settings.throttleMs },
      (message) => this.receive(message),
    );
    this.stopTimer = this.timers.every(Math.max(100, this.settings.staleMs / 4), () => this.refresh());
  }

  stop(): void {
    this.stopTimer?.();
    this.stopTimer = null;
    this.unsubscribe?.();
    this.unsubscribe = null;
    this.lastReceivedMs = null;
    this.frame.set(null);
    this.refresh();
  }

  dispose(): void {
    this.stop();
    this.stopListening();
  }

  private receive(message: unknown): void {
    const frame = this.parser.parse(message);
    if (!frame) return;
    this.lastReceivedMs = this.now();
    this.frame.set(frame);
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
      ageMs: this.lastReceivedMs == null ? null : this.now() - this.lastReceivedMs,
      staleMs: this.settings.staleMs,
    });
  }
}
