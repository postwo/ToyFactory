import { formatClock } from '../../../shared/lib/math';
import { EventLog } from './EventLog';

/** 자동·수동 시뮬레이션이 같이 쓰는 시계와 이벤트 기록 */
export class SimContext {
  readonly log = new EventLog();
  private elapsed = 0;

  get time(): number {
    return this.elapsed;
  }

  get clock(): string {
    return formatClock(this.elapsed);
  }

  advance(dt: number): void {
    this.elapsed += dt;
  }
}

/** 한 틱씩 진행되는 시뮬레이션 */
export interface Simulation {
  step(dt: number): void;
}
