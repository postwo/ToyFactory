import type { UnityCameraConfig } from '../../../config/env';
import { browserTimers, type RosbridgeClient, type Timers } from '../../../shared/rosbridge';
import { HOME_VIEW, pan, rotate, toTwist, zoom, type OrbitView } from './OrbitView';

/**
 * 화면 조작을 시점으로 바꿔 Unity 카메라에 보냅니다.
 * 끄는 동안에는 intervalMs 마다 한 번만 보내고, 마지막 값은 반드시 보냅니다.
 */
export class CameraControl {
  private view: OrbitView = HOME_VIEW;
  private cancelCooldown: (() => void) | null = null;
  private pending = false;

  constructor(
    private readonly config: UnityCameraConfig,
    private readonly client: RosbridgeClient,
    private readonly timers: Timers = browserTimers,
  ) {
    if (config.enabled) client.advertise(config.topic, config.type);
  }

  get enabled(): boolean {
    return this.config.enabled;
  }

  rotate(dx: number, dy: number): void {
    this.apply(rotate(this.view, dx, dy, this.config));
  }

  pan(dx: number, dy: number): void {
    this.apply(pan(this.view, dx, dy, this.config));
  }

  zoom(wheelDeltaY: number): void {
    this.apply(zoom(this.view, wheelDeltaY, this.config));
  }

  reset(): void {
    this.apply(HOME_VIEW);
  }

  dispose(): void {
    this.cancelCooldown?.();
    this.cancelCooldown = null;
    this.pending = false;
  }

  private apply(view: OrbitView): void {
    if (!this.config.enabled) return;
    this.view = view;
    if (this.cancelCooldown) this.pending = true;
    else this.send();
  }

  private send(): void {
    this.pending = false;
    this.client.publish(this.config.topic, toTwist(this.view));
    this.cancelCooldown = this.timers.after(this.config.intervalMs, () => {
      this.cancelCooldown = null;
      if (this.pending) this.send();
    });
  }
}
