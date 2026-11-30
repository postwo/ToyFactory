/** 화면의 제어 버튼과 같은 길로 명령을 보냅니다. 음성 전용의 다른 길은 두지 않습니다. */
import { describeProcess, type ProcessServices } from '../../process';

export type MotionCommand = 'START' | 'PAUSE' | 'RESUME';

export interface RobotControl {
  /** 비상 정지. 실패하면 이유를, 성공하면 빈 문자열 */
  emergencyStop(): Promise<string>;
  /** 지금 화면에 보이는 제어 버튼. RESET 은 비상 정지 중 */
  button(): MotionCommand | 'RESET' | null;
  /** 보냈으면 true. 연결이 없으면 false */
  send(command: MotionCommand): boolean;
  /** 화면 상태 띠에 보이는 공정 상태 */
  summary(): string;
}

export class ProcessRobotControl implements RobotControl {
  constructor(private readonly process: Pick<ProcessServices, 'safety' | 'commander' | 'store'>) {}

  async emergencyStop(): Promise<string> {
    await this.process.safety.stop();
    const status = this.process.safety.status.getSnapshot();
    return status.kind === 'stopFailed' ? status.reason : '';
  }

  button(): MotionCommand | 'RESET' | null {
    return describeProcess(this.process.store.snapshot.getSnapshot().process).control;
  }

  summary(): string {
    return describeProcess(this.process.store.snapshot.getSnapshot().process).banner.title;
  }

  send(command: MotionCommand): boolean {
    this.process.commander.send(command);
    return this.process.commander.status.getSnapshot().kind !== 'unsent';
  }
}
